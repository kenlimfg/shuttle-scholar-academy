from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import BusinessRecord, ParticipationTypeRecord, UserRecord
from tests.support import restart_client
from tests.test_attendance import AttendanceClient
from tests.test_management import CatalogClient, record_id, response_object


@pytest.fixture
def attendance(client: TestClient, owner: SessionResponse) -> AttendanceClient:
    return AttendanceClient(CatalogClient(client, owner))


def test_unicode_type_names_return_a_conflict_for_duplicate_creates_and_renames(
    attendance: AttendanceClient,
) -> None:
    catalog = attendance.catalog
    saved = catalog.create("participation-types", name="Élite", kind="trial")
    for name in ("Élite", "élite"):
        response = attendance.client.post(
            "/api/v1/participation-types",
            json={"name": name, "kind": "trial"},
            headers=catalog.headers,
        )
        assert response.status_code == 409
    other = catalog.create("participation-types", name="Visitor", kind="ad_hoc")
    assert catalog.update_response("participation-types", other, name="ÉLITE").status_code == 409
    assert catalog.update("participation-types", saved, name="ÉLITE")["name"] == "ÉLITE"


def test_custom_type_renames_history_and_moves_without_changing_fees(
    attendance: AttendanceClient, settings: Settings, application: FastAPI
) -> None:
    attendance.planner.source(fee=6500)
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    visitor = attendance.catalog.create("students", name="Visitor")
    kind = attendance.catalog.create("participation-types", name="Guest pass", kind="trial")
    original = attendance.read(plan.lessons[0].id)
    assert (
        attendance.add(
            original, record_id(visitor), kind="trial", participation_type_id=record_id(kind)
        ).status_code
        == 422
    )
    saved = attendance.roster(
        attendance.add(
            original,
            record_id(visitor),
            kind="trial",
            participation_type_id=record_id(kind),
            fee_amount_minor=0,
        )
    )
    guest = next(row for row in saved.participants if row.student_id == record_id(visitor))
    assert guest.participation_type_name == "Guest pass"
    target = attendance.read(plan.lessons[1].id)
    moved = attendance.move(saved, target, index=saved.participants.index(guest))
    assert moved.status_code == 200, moved.text
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        before = list(session.execute(text("SELECT * FROM lesson_participants ORDER BY id")))
    renamed = attendance.catalog.update("participation-types", kind, name="Guest trial")
    for lesson in [saved.lesson, target.lesson]:
        roster = attendance.read(lesson.id)
        matching = [row for row in roster.history if row.student_name == "Visitor"]
        assert len(matching) == 2
        assert all(row.participation_type_name == "Guest trial" for row in matching)
        assert all(row.participation_type_id == record_id(kind) for row in matching)
    with database.open_session() as session:
        assert (
            list(session.execute(text("SELECT * FROM lesson_participants ORDER BY id"))) == before
        )
    inactive = attendance.catalog.update("participation-types", renamed, is_active=False)
    another = attendance.read(plan.lessons[2].id)
    assert (
        attendance.add(
            another,
            record_id(visitor),
            kind="trial",
            participation_type_id=record_id(inactive),
            fee_amount_minor=0,
        ).status_code
        == 409
    )
    with restart_client(attendance.client, settings) as restarted:
        roster = restarted.get(f"/api/v1/lessons/{target.lesson.id}/attendance").json()
        guest_row = next(row for row in roster["participants"] if row["student_name"] == "Visitor")
        assert guest_row["participation_type_name"] == "Guest trial"
        assert guest_row["fee_amount_minor"] == 0


def test_type_validation_default_rename_and_access_controls(
    attendance: AttendanceClient, application: FastAPI, owner: SessionResponse
) -> None:
    client = attendance.client
    catalog = attendance.catalog
    defaults = client.get("/api/v1/participation-types").json()["items"]
    assert {row["id"] for row in defaults} == {"regular", "ad_hoc", "trial"}
    regular = response_object(client.get("/api/v1/participation-types/regular"))
    assert (
        catalog.update_response("participation-types", regular, is_active=False).status_code == 409
    )
    assert catalog.update_response("participation-types", regular, kind="trial").status_code == 409
    renamed = catalog.update("participation-types", regular, name="Weekly member")
    assert catalog.update_response("participation-types", regular, name="Stale").status_code == 409
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    assert (
        attendance.read(plan.lessons[0].id).participants[0].participation_type_name
        == renamed["name"]
    )
    assert (
        client.post(
            "/api/v1/participation-types", json={"name": "New", "kind": "ad_hoc"}
        ).status_code
        == 403
    )
    for fields in [{"name": " ", "kind": "trial"}, {"name": "New", "kind": "invalid"}]:
        assert (
            client.post(
                "/api/v1/participation-types", json=fields, headers=catalog.headers
            ).status_code
            == 422
        )
    assert (
        client.post(
            "/api/v1/participation-types",
            json={"name": "trial", "kind": "ad_hoc"},
            headers=catalog.headers,
        ).status_code
        == 409
    )
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="private", name="Other academy", timezone="UTC"))
        session.flush()
        session.add(
            ParticipationTypeRecord(
                id="private-type", business_id="private", name="Private", kind="trial"
            )
        )
    assert client.get("/api/v1/participation-types/private-type").status_code == 404
    visitor = catalog.create("students", name="Visitor")
    roster = attendance.read(plan.lessons[0].id)
    assert (
        attendance.add(roster, record_id(visitor), participation_type_id="private-type").status_code
        == 404
    )
    assert (
        attendance.add(roster, record_id(visitor), participation_type_id="trial").status_code == 409
    )
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.role = "coach"
    assert client.get("/api/v1/participation-types").status_code == 403
    assert catalog.update_response("participation-types", renamed, name="No").status_code == 403
