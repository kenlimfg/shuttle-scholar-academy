from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from tests.support import bootstrap_owner

INDEX_HTML = '<html><body><app-root></app-root><script src="main-123.js"></script></body></html>'
SCRIPT = 'console.log("compiled frontend fixture");'


@pytest.fixture
def frontend_directory(tmp_path: Path) -> Path:
    directory = tmp_path / "frontend"
    directory.mkdir()
    (directory / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (directory / "main-123.js").write_text(SCRIPT, encoding="utf-8")
    (tmp_path / "private.txt").write_text("Do not expose this file.", encoding="utf-8")
    return directory


@pytest.fixture
def client(frontend_directory: Path, settings: Settings) -> Iterator[TestClient]:
    with TestClient(
        create_app(static_directory=frontend_directory, settings=settings),
        base_url="http://127.0.0.1",
        client=("127.0.0.1", 50000),
    ) as test_client:
        yield test_client


@pytest.mark.parametrize("route", ["/", "/schedule"])
def test_serves_index_only_for_known_frontend_routes(client: TestClient, route: str) -> None:
    response = client.get(route)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert response.text == INDEX_HTML


def test_serves_compiled_javascript(client: TestClient) -> None:
    response = client.get("/main-123.js")

    assert response.status_code == 200
    assert response.headers["content-type"].split(";")[0] in {
        "text/javascript",
        "application/javascript",
    }
    assert response.text == SCRIPT


def test_static_mount_does_not_hide_api_routes(client: TestClient) -> None:
    bootstrap_owner(client)
    response = client.get("/api/v1/lessons")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json()["lessons"][0]["id"] == "sample-lesson-001"


@pytest.mark.parametrize(
    "route",
    [
        "/api",
        "/api/v1/missing",
        "/api/v1/lessons/missing",
        "/missing.js",
        "/assets/missing.css",
        "/unknown-page",
    ],
)
def test_unknown_paths_do_not_fall_back_to_index(client: TestClient, route: str) -> None:
    response = client.get(route)

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("route", ["/%2e%2e/private.txt", "/..%5Cprivate.txt"])
def test_cannot_serve_files_outside_frontend_directory(client: TestClient, route: str) -> None:
    response = client.get(route)

    assert response.status_code == 404
    assert "Do not expose this file." not in response.text


def test_missing_frontend_build_returns_actionable_error(
    tmp_path: Path, settings: Settings
) -> None:
    with TestClient(
        create_app(static_directory=tmp_path / "unbuilt", settings=settings)
    ) as test_client:
        response = test_client.get("/")

    assert response.status_code == 503
    assert "Build the Angular frontend" in response.json()["detail"]


def test_environment_can_select_frontend_directory(
    frontend_directory: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setenv("SHUTTLE_FRONTEND_DIST", str(frontend_directory))
    with TestClient(create_app(settings=settings)) as test_client:
        response = test_client.get("/")

    assert response.status_code == 200
    assert response.text == INDEX_HTML
