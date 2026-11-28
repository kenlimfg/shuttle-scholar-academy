from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.config import DataMode, Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import BusinessRecord, LessonRecord, UserRecord
from tests.support import OWNER_EMAIL, OWNER_PASSWORD, bootstrap_owner


def test_app_factory_does_not_create_data_until_startup(settings: Settings) -> None:
    create_app(settings=settings)
    assert not settings.data_dir.exists()
    assert not settings.database_path.exists()


def test_settings_select_separate_files_without_creating_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHUTTLE_DATA_DIR", str(tmp_path / "settings-data"))
    monkeypatch.setenv("SHUTTLE_DATA_MODE", "live")
    configured = Settings.from_environment()
    assert configured.database_path == tmp_path / "settings-data" / "shuttle-scholar-live.sqlite3"
    assert not configured.data_dir.exists()
    monkeypatch.setenv("SHUTTLE_DATA_MODE", "invalid")
    with pytest.raises(ValueError):
        Settings.from_environment()


def test_migrations_accounts_and_changed_lessons_survive_restart(settings: Settings) -> None:
    application = create_app(settings=settings)
    with TestClient(application, base_url="http://127.0.0.1", client=("127.0.0.1", 1)) as client:
        owner = bootstrap_owner(client)
        token = client.cookies[SESSION_COOKIE]
        database = cast(Database, application.state.database)
        with database.session_factory.begin() as session:
            lesson = session.get(LessonRecord, ("sample-lesson-001", owner.user.business_id))
            assert lesson is not None
            lesson.title = "A persisted title"
            assert lesson.starts_at == datetime(2026, 12, 5, 1, tzinfo=UTC)
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0002_students_and_resources"
            )
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 2)
    ) as restarted:
        assert restarted.get("/api/v1/auth/status").json()["setup_required"] is False
        restarted.cookies.set(SESSION_COOKIE, token)
        assert restarted.get("/api/v1/auth/session").json()["user"]["id"] == owner.user.id
        lessons = restarted.get("/api/v1/lessons").json()["lessons"]
        assert len(lessons) == 1
        assert lessons[0]["title"] == "A persisted title"
        assert lessons[0]["starts_at"] == "2026-12-05T01:00:00Z"


def test_sample_and_live_databases_have_separate_accounts_sessions_and_lessons(
    tmp_path: Path,
) -> None:
    sample = Settings(data_dir=tmp_path, data_mode=DataMode.SAMPLE)
    live = Settings(data_dir=tmp_path, data_mode=DataMode.LIVE)
    with TestClient(
        create_app(settings=sample), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as sample_client:
        bootstrap_owner(sample_client)
        sample_token = sample_client.cookies[SESSION_COOKIE]
        assert len(sample_client.get("/api/v1/lessons").json()["lessons"]) == 1
    with TestClient(
        create_app(settings=live), base_url="http://127.0.0.1", client=("127.0.0.1", 2)
    ) as live_client:
        live_client.cookies.set(SESSION_COOKIE, sample_token)
        assert live_client.get("/api/v1/auth/session").status_code == 401
        assert live_client.get("/api/v1/auth/status").json() == {
            "setup_required": True,
            "data_mode": "live",
        }
        assert (
            live_client.post(
                "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
            ).status_code
            == 401
        )
        live_client.cookies.clear()
        live_owner = bootstrap_owner(live_client)
        assert live_owner.data_mode == DataMode.LIVE
        assert live_client.get("/api/v1/lessons").json() == {
            "data_mode": "live",
            "business_timezone": "Asia/Singapore",
            "lessons": [],
        }
    assert sample.database_path.exists() and live.database_path.exists()
    assert sample.database_path != live.database_path


def test_business_queries_use_session_identity_not_request_parameters(
    application: FastAPI, client: TestClient, owner: SessionResponse
) -> None:
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other-business", name="Another Academy", timezone="UTC"))
        session.flush()
        session.add(
            UserRecord(
                id="other-owner",
                business_id="other-business",
                email="other@example.com",
                display_name="Other Owner",
                password_hash=PasswordHash.recommended().hash(OWNER_PASSWORD),
                role="owner",
                is_active=True,
            )
        )
        session.add(
            LessonRecord(
                id="sample-lesson-001",
                business_id="other-business",
                title="Private to another business",
                starts_at=datetime(2026, 12, 5, 1, tzinfo=UTC),
                ends_at=datetime(2026, 12, 5, 2, tzinfo=UTC),
                venue_name="Other venue",
                participant_count=2,
            )
        )
    response = client.get("/api/v1/lessons?business_id=other-business")
    assert response.json()["lessons"][0]["title"] == "Adult group"
    assert response.json()["business_timezone"] == "Asia/Singapore"
    assert [user["id"] for user in client.get("/api/v1/auth/users").json()["users"]] == [
        owner.user.id
    ]
    login = client.post(
        "/api/v1/auth/login", json={"email": "other@example.com", "password": OWNER_PASSWORD}
    )
    assert login.status_code == 200
    response = client.get(f"/api/v1/lessons?business_id={owner.user.business_id}")
    assert response.json()["lessons"][0]["title"] == "Private to another business"
    assert response.json()["business_timezone"] == "UTC"
    assert [user["id"] for user in client.get("/api/v1/auth/users").json()["users"]] == [
        "other-owner"
    ]


def test_foreign_keys_reject_orphan_accounts(application: FastAPI, client: TestClient) -> None:
    database = cast(Database, application.state.database)
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(
            UserRecord(
                id="orphan",
                business_id="missing",
                email="orphan@example.com",
                display_name="Orphan",
                password_hash="irrelevant",
                role="coach",
                is_active=True,
            )
        )
    with database.session_factory() as session:
        assert session.scalar(select(UserRecord)) is None
