from datetime import datetime
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.management.access import STALE_RECORD
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    CourtRecord,
    StudentEnrolmentRecord,
    UserRecord,
)
from tests.support import OWNER_PASSWORD

COLLECTIONS = ("students", "class-types", "venues", "courts", "coaches", "recurring-slots")


def response_object(response: httpx.Response) -> dict[str, object]:
    value: object = response.json()
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return cast(dict[str, object], value)


def record_id(record: dict[str, object]) -> str:
    value = record["id"]
    assert isinstance(value, str)
    return value


class CatalogClient:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.client = client
        self.headers = {"X-CSRF-Token": owner.csrf_token}

    def create(self, collection: str, **fields: object) -> dict[str, object]:
        response = self.client.post(f"/api/v1/{collection}", json=fields, headers=self.headers)
        assert response.status_code == 201, response.text
        return response_object(response)

    def update_response(
        self, collection: str, record: dict[str, object], **changes: object
    ) -> httpx.Response:
        fields = {
            key: value
            for key, value in record.items()
            if key not in {"id", "created_at", "updated_at", "currency"}
        }
        fields.update(changes)
        response: httpx.Response = self.client.put(
            f"/api/v1/{collection}/{record_id(record)}", json=fields, headers=self.headers
        )
        return response

    def update(
        self, collection: str, record: dict[str, object], **changes: object
    ) -> dict[str, object]:
        response = self.update_response(collection, record, **changes)
        assert response.status_code == 200, response.text
        return response_object(response)

    def create_example(self, collection: str) -> dict[str, object]:
        if collection == "class-types":
            return self.create(
                collection, name="Adult group", fee_unit="lesson", fee_scope="student"
            )
        if collection == "coaches":
            return self.create(collection, name="Sample assistant", rate_unit="hour")
        if collection == "courts":
            venue = self.create("venues", name="Sample venue")
            return self.create(
                collection, name="Court 1", venue_id=record_id(venue), court_type="Regular"
            )
        if collection == "recurring-slots":
            class_type = self.create_example("class-types")
            return self.create(
                collection,
                name="Saturday group",
                class_type_id=record_id(class_type),
                weekday=6,
                start_time="09:00",
                duration_minutes=60,
            )
        return self.create(collection, name="Sample record")


@pytest.fixture
def catalog(client: TestClient, owner: SessionResponse) -> CatalogClient:
    return CatalogClient(client, owner)


@pytest.mark.parametrize("collection", COLLECTIONS)
def test_collection_crud_archive_restore_and_stale_writes(
    client: TestClient, catalog: CatalogClient, collection: str
) -> None:
    created = catalog.create_example(collection)
    path = f"/api/v1/{collection}/{record_id(created)}"
    assert created["version"] == 1 and created["is_active"] is True
    assert "business_id" not in created
    assert client.get(path).json() == created
    assert created in client.get(f"/api/v1/{collection}").json()["items"]
    updated = catalog.update(collection, created, name="Changed name")
    assert updated["version"] == 2
    assert updated["created_at"] == created["created_at"]
    stale = catalog.update_response(collection, created, name="Stale name")
    assert stale.status_code == 409
    assert stale.json() == {"detail": STALE_RECORD, "code": "stale_version"}
    assert client.get(path).json()["name"] == "Changed name"
    inactive = catalog.update(collection, updated, is_active=False)
    assert inactive["version"] == 3
    assert inactive not in client.get(f"/api/v1/{collection}").json()["items"]
    assert inactive in client.get(f"/api/v1/{collection}?include_inactive=true").json()["items"]
    restored = catalog.update(collection, inactive, is_active=True)
    assert restored["version"] == 4
    assert client.get(path).json() == restored


@pytest.mark.parametrize("collection", COLLECTIONS)
def test_collection_requires_authentication(client: TestClient, collection: str) -> None:
    assert client.get(f"/api/v1/{collection}").status_code == 401


def test_coach_cannot_read_or_change_catalog_but_can_read_schedule(
    client: TestClient, catalog: CatalogClient
) -> None:
    records = {collection: catalog.create_example(collection) for collection in COLLECTIONS}
    account = client.post(
        "/api/v1/auth/users",
        headers=catalog.headers,
        json={
            "display_name": "Coach",
            "email": "coach@example.com",
            "password": OWNER_PASSWORD,
            "role": "coach",
        },
    )
    assert account.status_code == 201
    login = client.post(
        "/api/v1/auth/login", json={"email": "coach@example.com", "password": OWNER_PASSWORD}
    )
    assert login.status_code == 200
    coach = CatalogClient(client, SessionResponse.model_validate(login.json()))
    for collection, record in records.items():
        assert client.get(f"/api/v1/{collection}").status_code == 403
        assert client.get(f"/api/v1/{collection}/{record_id(record)}").status_code == 403
        assert coach.update_response(collection, record, name="Forbidden").status_code == 403
        fields = {
            key: value
            for key, value in record.items()
            if key not in {"id", "version", "created_at", "updated_at", "currency"}
        }
        assert (
            client.post(f"/api/v1/{collection}", json=fields, headers=coach.headers).status_code
            == 403
        )
    assert client.get("/api/v1/lessons").status_code == 200


def test_management_writes_keep_csrf_and_origin_protection(
    client: TestClient, catalog: CatalogClient
) -> None:
    assert client.post("/api/v1/venues", json={"name": "Blocked"}).status_code == 403
    assert (
        client.post(
            "/api/v1/venues",
            json={"name": "Blocked"},
            headers={**catalog.headers, "Origin": "https://other.example.com"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/venues").json() == {"items": []}


@pytest.mark.parametrize(
    ("collection", "amount_field"),
    [
        ("class-types", "fee_amount_minor"),
        ("courts", "hourly_rate_minor"),
        ("coaches", "rate_amount_minor"),
    ],
)
def test_unset_and_explicit_zero_rates_are_distinct(
    catalog: CatalogClient, collection: str, amount_field: str
) -> None:
    unknown = catalog.create_example(collection)
    assert unknown[amount_field] is None
    assert unknown["currency"] == "SGD"
    free = catalog.update(collection, unknown, **{amount_field: 0})
    assert free[amount_field] == 0
    reset = catalog.update(collection, free, **{amount_field: None})
    assert reset[amount_field] is None


@pytest.mark.parametrize("amount", [-1, 0.5, True, "0", 9007199254740992])
def test_rates_reject_negative_fractional_coerced_or_unsafe_values(
    client: TestClient, catalog: CatalogClient, amount: object
) -> None:
    assert (
        client.post(
            "/api/v1/coaches",
            headers=catalog.headers,
            json={"name": "Coach", "rate_unit": "hour", "rate_amount_minor": amount},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("players_per_court", 0),
        ("players_per_coach", -1),
        ("fee_scope", "pair"),
        ("fee_unit", "month"),
    ],
)
def test_class_type_inputs_are_validated(
    client: TestClient, catalog: CatalogClient, field: str, value: object
) -> None:
    assert (
        client.post(
            "/api/v1/class-types",
            headers=catalog.headers,
            json={
                "name": "Class",
                "fee_unit": "lesson",
                "fee_scope": "student",
                field: value,
            },
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("weekday", 0),
        ("weekday", 8),
        ("weekday", True),
        ("start_time", "24:00"),
        ("start_time", "9:00"),
        ("start_time", "09:00:00"),
        ("start_time", "0\u0661:30"),
        ("start_time", "01:3\u0660"),
        ("duration_minutes", 0),
        ("duration_minutes", 1441),
    ],
)
def test_recurring_slot_inputs_are_validated(
    client: TestClient, catalog: CatalogClient, field: str, value: object
) -> None:
    class_type = catalog.create_example("class-types")
    assert (
        client.post(
            "/api/v1/recurring-slots",
            headers=catalog.headers,
            json={
                "name": "Slot",
                "class_type_id": record_id(class_type),
                "weekday": 1,
                "start_time": "09:00",
                "duration_minutes": 60,
                field: value,
            },
        ).status_code
        == 422
    )


def test_put_requires_full_fields_and_rejects_client_ownership(
    client: TestClient, catalog: CatalogClient
) -> None:
    venue = catalog.create(
        "venues", name="Original", address="Keep this address", notes="Keep notes"
    )
    path = f"/api/v1/venues/{record_id(venue)}"
    assert (
        client.put(
            path, headers=catalog.headers, json={"name": "Partial", "version": 1}
        ).status_code
        == 422
    )
    assert client.get(path).json() == venue
    assert (
        client.post(
            "/api/v1/venues",
            headers=catalog.headers,
            json={"name": "Forged", "business_id": "other"},
        ).status_code
        == 422
    )


def test_student_memberships_are_retained_and_changed_atomically_under_version(
    client: TestClient, catalog: CatalogClient, application: FastAPI, owner: SessionResponse
) -> None:
    first = catalog.create_example("recurring-slots")
    second = catalog.create_example("recurring-slots")
    student = catalog.create("students", name="Student", recurring_slot_ids=[record_id(first)])
    database = cast(Database, application.state.database)
    with database.session_factory() as session:
        initial = session.get(
            StudentEnrolmentRecord, (owner.user.business_id, record_id(student), record_id(first))
        )
        assert initial is not None
        original_created_at = initial.created_at
    removed = catalog.update("students", student, recurring_slot_ids=[])
    assert removed["version"] == 2
    with database.session_factory() as session:
        retained = session.scalar(select(StudentEnrolmentRecord))
        assert retained is not None and retained.is_active is False
        assert retained.created_at == original_created_at
    restored = catalog.update(
        "students", removed, recurring_slot_ids=[record_id(first), record_id(second)]
    )
    assert restored["version"] == 3
    stale = catalog.update_response("students", removed, recurring_slot_ids=[])
    assert stale.status_code == 409
    assert client.get(f"/api/v1/students/{record_id(student)}").json() == restored
    with database.session_factory() as session:
        memberships = list(session.scalars(select(StudentEnrolmentRecord)))
        assert len(memberships) == 2 and all(row.is_active for row in memberships)
        original = next(row for row in memberships if row.recurring_slot_id == record_id(first))
        assert original.created_at == original_created_at
    assert (
        client.post(
            "/api/v1/students",
            headers=catalog.headers,
            json={
                "name": "Duplicate slots",
                "recurring_slot_ids": [record_id(first), record_id(first)],
            },
        ).status_code
        == 422
    )


def test_membership_only_update_advances_version_with_a_fixed_clock(
    catalog: CatalogClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    slot = catalog.create_example("recurring-slots")
    student = catalog.create("students", name="Student")
    frozen_time = datetime.fromisoformat(str(student["updated_at"]))

    class FixedClock:
        @staticmethod
        def now(zone: object = None) -> datetime:
            return frozen_time

    monkeypatch.setattr("shuttle_scholar.management.access.datetime", FixedClock)
    updated = catalog.update("students", student, recurring_slot_ids=[record_id(slot)])
    assert updated["version"] == 2
    assert updated["updated_at"] == student["updated_at"]
    assert catalog.update_response("students", student, recurring_slot_ids=[]).status_code == 409


def test_archival_dependencies_and_inactive_membership_restoration(
    client: TestClient, catalog: CatalogClient
) -> None:
    venue = catalog.create_example("venues")
    court = catalog.create("courts", name="Court", venue_id=record_id(venue), court_type="Regular")
    blocked = catalog.update_response("venues", venue, is_active=False)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "conflict"
    assert blocked.json()["detail"] != STALE_RECORD
    court = catalog.update("courts", court, is_active=False)
    class_type = catalog.create_example("class-types")
    slot = catalog.create(
        "recurring-slots",
        name="Slot",
        class_type_id=record_id(class_type),
        venue_id=record_id(venue),
        weekday=1,
        start_time="09:00",
        duration_minutes=60,
    )
    assert catalog.update_response("class-types", class_type, is_active=False).status_code == 409
    assert catalog.update_response("venues", venue, is_active=False).status_code == 409
    student = catalog.create("students", name="Student", recurring_slot_ids=[record_id(slot)])
    assert catalog.update_response("recurring-slots", slot, is_active=False).status_code == 409
    student = catalog.update("students", student, is_active=False)
    slot = catalog.update("recurring-slots", slot, is_active=False)
    student = catalog.update("students", student, notes="Keep inactive membership")
    assert student["recurring_slot_ids"] == [record_id(slot)]
    assert catalog.update_response("students", student, is_active=True).status_code == 409
    assert (
        client.post(
            "/api/v1/students",
            headers=catalog.headers,
            json={
                "name": "New assignment",
                "recurring_slot_ids": [record_id(slot)],
            },
        ).status_code
        == 409
    )
    venue = catalog.update("venues", venue, is_active=False)
    assert catalog.update_response("courts", court, is_active=True).status_code == 409
    assert catalog.update_response("recurring-slots", slot, is_active=True).status_code == 409
    venue = catalog.update("venues", venue, is_active=True)
    slot = catalog.update("recurring-slots", slot, is_active=True)
    assert catalog.update("students", student, is_active=True)["is_active"] is True


def test_business_isolation_and_database_foreign_keys(
    client: TestClient, catalog: CatalogClient, application: FastAPI
) -> None:
    records = {collection: catalog.create_example(collection) for collection in COLLECTIONS}
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other-business", name="Other academy", timezone="UTC"))
        session.flush()
        session.add(
            UserRecord(
                id="other-owner",
                business_id="other-business",
                display_name="Owner",
                email="other@example.com",
                password_hash=PasswordHash.recommended().hash(OWNER_PASSWORD),
                role="owner",
                is_active=True,
            )
        )
    login = client.post(
        "/api/v1/auth/login", json={"email": "other@example.com", "password": OWNER_PASSWORD}
    )
    assert login.status_code == 200
    other = CatalogClient(client, SessionResponse.model_validate(login.json()))
    for collection, record in records.items():
        assert client.get(f"/api/v1/{collection}?include_inactive=true").json() == {"items": []}
        assert client.get(f"/api/v1/{collection}/{record_id(record)}").status_code == 404
        assert other.update_response(collection, record, name="Forbidden").status_code == 404
    venue_id = record_id(records["venues"])
    assert (
        client.post(
            "/api/v1/courts",
            headers=other.headers,
            json={"name": "Foreign venue", "venue_id": venue_id, "court_type": "Regular"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/recurring-slots",
            headers=other.headers,
            json={
                "name": "Foreign class",
                "class_type_id": record_id(records["class-types"]),
                "weekday": 1,
                "start_time": "09:00",
                "duration_minutes": 60,
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/students",
            headers=other.headers,
            json={
                "name": "Foreign slot",
                "recurring_slot_ids": [record_id(records["recurring-slots"])],
            },
        ).status_code
        == 404
    )
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(
            CourtRecord(
                id="cross-business",
                business_id="other-business",
                name="Invalid",
                venue_id=venue_id,
                court_type="Regular",
                notes="",
            )
        )
