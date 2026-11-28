from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import SessionRecord, UserRecord
from tests.support import OWNER_EMAIL, OWNER_PASSWORD, OWNER_REQUEST, bootstrap_owner


def test_setup_creates_owner_once_and_stores_only_hashed_secrets(
    client: TestClient, application: FastAPI
) -> None:
    assert client.get("/api/v1/auth/status").json() == {
        "setup_required": True,
        "data_mode": "sample",
    }
    response = client.post("/api/v1/auth/bootstrap", json=OWNER_REQUEST)
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "owner"
    assert "password" not in response.text
    cookie_header = response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=strict" in cookie_header
    assert "max-age=43200" in cookie_header
    assert "secure" not in cookie_header
    assert client.get("/api/v1/auth/status").json()["setup_required"] is False
    assert client.post("/api/v1/auth/bootstrap", json=OWNER_REQUEST).status_code == 409
    database = cast(Database, application.state.database)
    with database.session_factory() as session:
        user = session.scalar(select(UserRecord))
        token = session.scalar(select(SessionRecord))
        assert user is not None and user.password_hash.startswith("$argon2id$")
        assert OWNER_PASSWORD not in user.password_hash
        assert token is not None and len(token.token_hash) == 64
        assert token.token_hash != client.cookies[SESSION_COOKIE]
        assert token.expires_at - token.created_at == timedelta(hours=12)


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_setup_rejects_invalid_password_lengths(client: TestClient, password: str) -> None:
    assert (
        client.post(
            "/api/v1/auth/bootstrap", json={**OWNER_REQUEST, "password": password}
        ).status_code
        == 422
    )
    assert client.get("/api/v1/auth/status").json()["setup_required"] is True


@pytest.mark.parametrize(
    ("client_address", "base_url"),
    [("192.168.1.2", "http://127.0.0.1"), ("127.0.0.1", "http://untrusted.example.com")],
)
def test_first_owner_requires_a_local_client_and_host(
    application: FastAPI, client_address: str, base_url: str
) -> None:
    with TestClient(application, base_url=base_url, client=(client_address, 50000)) as remote:
        response = remote.post("/api/v1/auth/bootstrap", json=OWNER_REQUEST)
        assert response.status_code == 403
        assert remote.get("/api/v1/auth/status").json()["setup_required"] is True


def test_concurrent_bootstrap_creates_only_one_owner(settings: Settings) -> None:
    with (
        TestClient(
            create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
        ) as first,
        TestClient(
            create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 2)
        ) as second,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        one = executor.submit(first.post, "/api/v1/auth/bootstrap", json=OWNER_REQUEST)
        two = executor.submit(second.post, "/api/v1/auth/bootstrap", json=OWNER_REQUEST)
        assert sorted([one.result().status_code, two.result().status_code]) == [201, 409]


def test_login_normalizes_email_and_logout_revokes_the_stored_session(
    client: TestClient, owner: SessionResponse
) -> None:
    old_token = client.cookies[SESSION_COOKIE]
    logout = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": owner.csrf_token})
    assert logout.status_code == 204
    assert not logout.content
    assert SESSION_COOKIE not in client.cookies
    client.cookies.set(SESSION_COOKIE, old_token)
    assert client.get("/api/v1/auth/session").status_code == 401
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login", json={"email": OWNER_EMAIL.upper(), "password": OWNER_PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == OWNER_EMAIL
    assert client.cookies[SESSION_COOKIE] != old_token
    assert client.get("/api/v1/auth/session").json() == response.json()


def test_login_failure_does_not_reveal_whether_the_email_exists(
    client: TestClient, owner: SessionResponse
) -> None:
    known = client.post("/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": "incorrect"})
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "unknown@example.com", "password": "incorrect"}
    )
    assert known.status_code == unknown.status_code == 401
    assert known.json() == unknown.json() == {"detail": "Email or password is incorrect."}


def test_expired_or_deactivated_sessions_cannot_access_records(
    client: TestClient, owner: SessionResponse, application: FastAPI
) -> None:
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        record = session.scalar(select(SessionRecord))
        assert record is not None
        record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert client.get("/api/v1/auth/session").status_code == 401
    assert client.get("/api/v1/lessons").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        ).status_code
        == 200
    )
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.is_active = False
    assert client.get("/api/v1/lessons").status_code == 401


def test_mutations_require_session_csrf_and_matching_origin(
    client: TestClient, owner: SessionResponse
) -> None:
    for headers in ({}, {"X-CSRF-Token": "incorrect"}):
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": owner.csrf_token, "Origin": "https://untrusted.example.com"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/auth/session").status_code == 200
    assert (
        client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": owner.csrf_token, "Origin": "http://127.0.0.1"},
        ).status_code
        == 204
    )


def test_cross_origin_setup_and_login_are_rejected(client: TestClient) -> None:
    headers = {"Origin": "https://untrusted.example.com"}
    assert (
        client.post("/api/v1/auth/bootstrap", json=OWNER_REQUEST, headers=headers).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
            headers=headers,
        ).status_code
        == 403
    )


def test_non_ascii_csrf_header_is_rejected_without_ending_the_session(
    client: TestClient, owner: SessionResponse
) -> None:
    response = client.post("/api/v1/auth/logout", headers={b"X-CSRF-Token": b"\xff"})

    assert response.status_code == 403
    assert response.json() == {"detail": "The request is missing a valid CSRF token."}
    assert client.get("/api/v1/auth/session").status_code == 200


def test_explicit_trusted_development_origin_and_secure_cookies(settings: Settings) -> None:
    configured = replace(settings, trusted_origins=("http://localhost:4200",), secure_cookies=True)
    with TestClient(
        create_app(settings=configured), base_url="https://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        response = client.post(
            "/api/v1/auth/bootstrap",
            json=OWNER_REQUEST,
            headers={"Origin": "http://localhost:4200"},
        )
        assert response.status_code == 201
        assert "Secure" in response.headers["set-cookie"]
        assert client.get("/api/v1/auth/session").status_code == 200


def test_owner_can_add_accounts_but_coaches_cannot_manage_them(
    client: TestClient, owner: SessionResponse
) -> None:
    request = {
        "display_name": "Second Coach",
        "email": "coach@example.com",
        "password": "A second proper password!",
        "role": "coach",
    }
    headers = {"X-CSRF-Token": owner.csrf_token}
    response = client.post("/api/v1/auth/users", json=request, headers=headers)
    assert response.status_code == 201
    assert response.json()["business_id"] == owner.user.business_id
    assert len(client.get("/api/v1/auth/users").json()["users"]) == 2
    assert client.post("/api/v1/auth/users", json=request, headers=headers).status_code == 409
    assert (
        client.post(
            "/api/v1/auth/users",
            json={**request, "business_id": "another-business"},
            headers=headers,
        ).status_code
        == 422
    )
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login", json={"email": request["email"], "password": request["password"]}
    )
    assert login.status_code == 200
    assert client.get("/api/v1/lessons").status_code == 200
    assert client.get("/api/v1/auth/users").status_code == 403
    assert (
        client.post(
            "/api/v1/auth/users", json=request, headers={"X-CSRF-Token": login.json()["csrf_token"]}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": owner.csrf_token}).status_code
        == 403
    )


def test_login_throttle_survives_restart(settings: Settings) -> None:
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        bootstrap_owner(client)
        for _ in range(5):
            assert (
                client.post(
                    "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": "incorrect"}
                ).status_code
                == 401
            )
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 2)
    ) as restarted:
        response = restarted.post(
            "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert response.status_code == 429
        assert response.headers["retry-after"] == "900"
