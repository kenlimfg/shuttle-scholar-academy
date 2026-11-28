from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from tests.support import bootstrap_owner


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def application(settings: Settings, tmp_path: Path) -> FastAPI:
    return create_app(static_directory=tmp_path / "unbuilt", settings=settings)


@pytest.fixture
def client(application: FastAPI) -> Iterator[TestClient]:
    with TestClient(
        application, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)
    ) as test_client:
        yield test_client


@pytest.fixture
def owner(client: TestClient) -> SessionResponse:
    return bootstrap_owner(client)
