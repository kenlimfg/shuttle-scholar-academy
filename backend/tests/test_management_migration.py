from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import text

from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.migrations import __file__ as migration_module_path
from shuttle_scholar.persistence.database import Database
from tests.support import OWNER_EMAIL, OWNER_PASSWORD, bootstrap_owner
from tests.test_management import CatalogClient, record_id


def test_upgrade_preserves_existing_p02_accounts_and_lessons(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option(
        "script_location", str(Path(migration_module_path).parent).replace("%", "%%")
    )
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001_local_accounts")
            connection.execute(
                text(
                    "INSERT INTO businesses (id, name, timezone) "
                    "VALUES ('existing-business', 'Existing academy', 'Asia/Singapore')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, business_id, email, display_name, "
                    "password_hash, role, is_active) VALUES ('existing-owner', "
                    "'existing-business', :email, 'Existing owner', :password, 'owner', 1)"
                ),
                {"email": OWNER_EMAIL, "password": PasswordHash.recommended().hash(OWNER_PASSWORD)},
            )
            connection.execute(
                text("INSERT INTO installation (id, business_id) VALUES (1, 'existing-business')")
            )
            connection.execute(
                text(
                    "INSERT INTO lessons (id, business_id, title, starts_at, ends_at, "
                    "venue_name, participant_count) "
                    "VALUES ('existing-lesson', 'existing-business', 'Keep this lesson', "
                    "'2026-12-05 01:00:00.000000', '2026-12-05 02:00:00.000000', "
                    "'Existing venue', 6)"
                )
            )
    finally:
        database.close()

    for _ in range(2):
        with TestClient(
            create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
        ) as client:
            assert client.get("/api/v1/auth/status").json()["setup_required"] is False
            login = client.post(
                "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
            )
            assert login.status_code == 200
            assert login.json()["user"]["id"] == "existing-owner"
            lessons = client.get("/api/v1/lessons").json()["lessons"]
            assert len(lessons) == 1 and lessons[0]["title"] == "Keep this lesson"
            assert client.get("/api/v1/students").json() == {"items": []}
            assert client.get("/api/v1/class-types").json() == {"items": []}


def test_catalog_and_student_memberships_survive_restart(settings: Settings) -> None:
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        catalog = CatalogClient(client, bootstrap_owner(client))
        slot = catalog.create_example("recurring-slots")
        student = catalog.create(
            "students",
            name="Persisted student",
            billing_frequency="after_lesson",
            recurring_slot_ids=[record_id(slot)],
        )
        token = client.cookies[SESSION_COOKIE]
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        client.cookies.set(SESSION_COOKIE, token)
        assert client.get(f"/api/v1/students/{record_id(student)}").json() == student
        assert client.get(f"/api/v1/recurring-slots/{record_id(slot)}").json() == slot
