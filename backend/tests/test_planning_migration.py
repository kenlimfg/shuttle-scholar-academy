from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import text

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ClassTypeRecord,
    InstallationRecord,
    RecurringSlotRecord,
    StudentEnrolmentRecord,
    StudentRecord,
    UserRecord,
)
from tests.support import OWNER_EMAIL, OWNER_PASSWORD
from tests.test_management import CatalogClient
from tests.test_monthly_planning import Planner


def test_upgrade_keeps_p04_sources_and_legacy_lessons_and_persists_draft_ids(
    settings: Settings,
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0002_students_and_resources")
        with database.session_factory.begin() as session:
            session.add(
                BusinessRecord(id="business", name="Existing academy", timezone="Asia/Singapore")
            )
            session.flush()
            session.add(
                UserRecord(
                    id="owner",
                    business_id="business",
                    display_name="Owner",
                    email=OWNER_EMAIL,
                    password_hash=PasswordHash.recommended().hash(OWNER_PASSWORD),
                    role="owner",
                    is_active=True,
                )
            )
            session.add(InstallationRecord(id=1, business_id="business"))
            session.add(
                ClassTypeRecord(
                    id="class-type",
                    business_id="business",
                    name="Existing class",
                    fee_unit="lesson",
                    fee_scope="student",
                    fee_amount_minor=None,
                )
            )
            session.add(
                StudentRecord(id="student", business_id="business", name="Existing student")
            )
            session.flush()
            session.add(
                RecurringSlotRecord(
                    id="slot",
                    business_id="business",
                    name="Existing weekly class",
                    class_type_id="class-type",
                    weekday=1,
                    start_time="19:00",
                    duration_minutes=60,
                )
            )
            session.flush()
            session.add(
                StudentEnrolmentRecord(
                    business_id="business", student_id="student", recurring_slot_id="slot"
                )
            )
            session.execute(
                text(
                    "INSERT INTO lessons (id, business_id, title, starts_at, ends_at, "
                    "venue_name, participant_count) "
                    "VALUES ('legacy', 'business', 'Legacy lesson', '2026-12-05 01:00:00.000000', "
                    "'2026-12-05 02:00:00.000000', 'Existing hall', 6)"
                )
            )
    finally:
        database.close()

    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        login = client.post(
            "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert login.status_code == 200
        planner = Planner(CatalogClient(client, SessionResponse.model_validate(login.json())))
        assert client.get("/api/v1/students/student").json()["recurring_slot_ids"] == ["slot"]
        legacy = client.get("/api/v1/lessons").json()["lessons"]
        assert len(legacy) == 1 and legacy[0]["id"] == "legacy"
        assert legacy[0]["participant_count"] == 6 and legacy[0]["venue_name"] == "Existing hall"
        plan = planner.exclude_first(planner.generate("2026-12"))
        assert len(plan.lessons) == 4
        assert plan.lessons[0].participants[0].student_id == "student"
        token = client.cookies[SESSION_COOKIE]
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as restarted:
        restarted.cookies.set(SESSION_COOKIE, token)
        response = restarted.get("/api/v1/monthly-plans/2026-12")
        assert Planner.plan(response) == plan
        assert restarted.get("/api/v1/lessons").json()["lessons"] == legacy
