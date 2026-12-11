from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import MetaData, inspect, select, text

from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ClassTypeRecord,
    InstallationRecord,
    RecurringSlotRecord,
    StudentRecord,
    UserRecord,
)
from tests.support import OWNER_EMAIL, OWNER_PASSWORD


def test_v0008_upgrade_preserves_bookings_and_resolves_renamed_default_labels(
    settings: Settings,
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0008_lesson_figures")
        prior = MetaData()
        prior.reflect(bind=database.engine)
        with database.session_factory.begin() as session:
            session.add(BusinessRecord(id="academy", name="Academy", timezone="Asia/Singapore"))
            session.flush()
            session.add(InstallationRecord(id=1, business_id="academy"))
            session.add(
                UserRecord(
                    id="owner",
                    business_id="academy",
                    display_name="Owner",
                    email=OWNER_EMAIL,
                    password_hash=PasswordHash.recommended().hash(OWNER_PASSWORD),
                    role="owner",
                )
            )
            session.add(
                ClassTypeRecord(
                    id="class",
                    business_id="academy",
                    name="Class",
                    fee_unit="lesson",
                    fee_scope="student",
                )
            )
            session.execute(
                prior.tables["monthly_plans"]
                .insert()
                .values(
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                    id="plan",
                    version=1,
                    business_id="academy",
                    month="2026-12",
                    status="confirmed",
                    business_timezone="Asia/Singapore",
                    currency="SGD",
                )
            )
            for kind in ("regular", "ad_hoc", "trial"):
                session.add(StudentRecord(id=kind, business_id="academy", name=kind))
            session.flush()
            session.add(
                RecurringSlotRecord(
                    id="slot",
                    business_id="academy",
                    name="Monday",
                    class_type_id="class",
                    weekday=1,
                    start_time="19:00",
                    duration_minutes=60,
                )
            )
            session.flush()
            starts_at = datetime(2026, 12, 7, 11, tzinfo=UTC)
            session.flush()
            session.execute(
                prior.tables["lessons"]
                .insert()
                .values(
                    id="lesson",
                    business_id="academy",
                    title="Class",
                    starts_at=starts_at,
                    ends_at=starts_at + timedelta(hours=1),
                    participant_count=3,
                    monthly_plan_id="plan",
                    recurring_slot_id="slot",
                    local_date=date(2026, 12, 7),
                    class_type_name="Class",
                    fee_unit="lesson",
                    fee_scope="student",
                )
            )
            session.flush()
            for kind, fee in (("regular", 6500), ("ad_hoc", 7200), ("trial", 0)):
                session.flush()
                session.execute(
                    prior.tables["lesson_participants"]
                    .insert()
                    .values(
                        source_active=True,
                        included=True,
                        id=kind,
                        business_id="academy",
                        lesson_id="lesson",
                        student_id=kind,
                        student_name=kind,
                        billing_frequency="after_lesson",
                        kind=kind,
                        fee_amount_minor=fee,
                        attendance_status="absent",
                        attendance_note="Saved note",
                    )
                )
        tables = [
            table
            for table in inspect(database.engine).get_table_names()
            if table != "alembic_version"
        ]
        with database.open_session() as session:
            before = {table: list(session.execute(select(prior.tables[table]))) for table in tables}
        database.initialize()
        database.initialize()
        with database.open_session() as session:
            for table in tables:
                assert list(session.execute(select(prior.tables[table]))) == before[table]
            assert session.scalar(text("SELECT count(*) FROM participation_types")) == 3
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
    finally:
        database.close()
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        signed_in = client.post(
            "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert signed_in.status_code == 200
        for kind in ("regular", "ad_hoc", "trial"):
            response = client.put(
                f"/api/v1/participation-types/{kind}",
                headers={"X-CSRF-Token": signed_in.json()["csrf_token"]},
                json={"name": f"Renamed {kind}", "kind": kind, "version": 1, "is_active": True},
            )
            assert response.status_code == 200, response.text
        roster = client.get("/api/v1/lessons/lesson/attendance").json()
        assert {row["participation_type_name"] for row in roster["participants"]} == {
            f"Renamed {kind}" for kind in ("regular", "ad_hoc", "trial")
        }
        assert sorted(row["fee_amount_minor"] for row in roster["participants"]) == [0, 6500, 7200]
        assert all(row["attendance_note"] == "Saved note" for row in roster["participants"])
