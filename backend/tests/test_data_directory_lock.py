from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.locking import DataDirectoryLock


def test_direct_server_holds_lock_until_shutdown(settings: Settings) -> None:
    other = DataDirectoryLock(settings.data_dir)
    with TestClient(create_app(settings=settings)) as client:
        with pytest.raises(RuntimeError, match="already using this data directory"):
            other.acquire()
        with pytest.raises(RuntimeError, match="already using this data directory"):
            with TestClient(create_app(settings=settings)):
                pytest.fail("A second server must not start against the same data.")
        assert client.get("/api/v1/health").status_code == 200
    other.acquire()
    other.release()


def test_failed_migration_releases_lifetime_lock(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_migration(database: Database) -> None:
        raise RuntimeError("Injected migration failure")

    monkeypatch.setattr(Database, "initialize", fail_migration)
    with pytest.raises(RuntimeError, match="Injected migration failure"):
        with TestClient(create_app(settings=settings)):
            pytest.fail("Startup must fail when migration fails.")
    lock = DataDirectoryLock(settings.data_dir)
    lock.acquire()
    lock.release()


def test_launcher_owned_lock_is_retained_by_application(settings: Settings) -> None:
    launcher_lock = DataDirectoryLock(settings.data_dir)
    launcher_lock.acquire()
    contender = DataDirectoryLock(settings.data_dir)
    try:
        with TestClient(create_app(settings=settings, directory_lock_held=True)) as client:
            assert client.get("/api/v1/health").status_code == 200
        with pytest.raises(RuntimeError, match="already using this data directory"):
            contender.acquire()
    finally:
        launcher_lock.release()
    contender.acquire()
    contender.release()


def test_reacquiring_one_lock_cannot_lose_its_handle(tmp_path: Path) -> None:
    lock = DataDirectoryLock(tmp_path)
    lock.acquire()
    try:
        with pytest.raises(RuntimeError, match="already held"):
            lock.acquire()
    finally:
        lock.release()
    lock.acquire()
    lock.release()
    lock.release()
