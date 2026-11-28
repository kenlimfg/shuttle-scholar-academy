import asyncio
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import pytest
from fastapi import FastAPI
from shuttle_scholar.config import Settings

from desktop.server import DesktopServer, ServerState


def create_test_application(frontend_directory: Path, settings: Settings) -> FastAPI:
    application = FastAPI()

    @application.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


@pytest.fixture
def controller(tmp_path: Path) -> Iterator[DesktopServer]:
    frontend_directory = tmp_path / "frontend"
    frontend_directory.mkdir()
    (frontend_directory / "index.html").write_text("Desktop fixture", encoding="utf-8")
    server = DesktopServer(
        Settings(data_dir=tmp_path / "data"),
        frontend_directory,
        port=0,
        app_factory=create_test_application,
    )
    yield server
    server.close()


def wait_for_state(controller: DesktopServer, expected: ServerState) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = controller.status
        if status.state == expected:
            return
        if status.state == ServerState.FAILED:
            pytest.fail(status.error or "The server failed.")
        time.sleep(0.02)
    pytest.fail(f"Expected {expected}, received {controller.status.state}.")


def test_start_and_stop_own_the_listener(controller: DesktopServer) -> None:
    controller.start()
    wait_for_state(controller, ServerState.RUNNING)
    status = controller.status
    assert status.local_url is not None
    assert status.bound_host == "127.0.0.1"
    assert status.phone_urls == ()
    with build_opener(ProxyHandler({})).open(
        f"{status.local_url}/api/v1/health", timeout=2
    ) as response:
        assert response.status == 200
    with pytest.raises(RuntimeError, match="already running"):
        controller.start()
    controller.close()
    assert controller.status.state == ServerState.STOPPED
    port = int(status.local_url.rsplit(":", 1)[1])
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.settimeout(1)
        assert connection.connect_ex(("127.0.0.1", port)) != 0


def test_duplicate_data_directory_is_rejected_and_lock_released(
    controller: DesktopServer, tmp_path: Path
) -> None:
    other = DesktopServer(
        controller.settings, tmp_path / "frontend", port=0, app_factory=create_test_application
    )
    try:
        controller.start()
        wait_for_state(controller, ServerState.RUNNING)
        with pytest.raises(RuntimeError, match="already using this data directory"):
            other.start()
        controller.close()
        other.start()
        wait_for_state(other, ServerState.RUNNING)
    finally:
        other.close()


def test_port_conflict_does_not_attach_to_or_close_another_listener(tmp_path: Path) -> None:
    frontend_directory = tmp_path / "frontend"
    frontend_directory.mkdir()
    (frontend_directory / "index.html").touch()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as foreign_listener:
        foreign_listener.bind(("127.0.0.1", 0))
        foreign_listener.listen()
        server = DesktopServer(
            Settings(data_dir=tmp_path / "data"),
            frontend_directory,
            port=foreign_listener.getsockname()[1],
            app_factory=create_test_application,
        )
        try:
            with pytest.raises(OSError):
                server.start()
            assert server.status.state == ServerState.FAILED
            assert foreign_listener.fileno() != -1
            with socket.create_connection(foreign_listener.getsockname(), timeout=1):
                pass
        finally:
            server.close()


def test_failed_start_releases_data_directory_lock(tmp_path: Path) -> None:
    def failing_application(frontend_directory: Path, settings: Settings) -> FastAPI:
        raise RuntimeError("Application initialization failed")

    frontend_directory = tmp_path / "frontend"
    frontend_directory.mkdir()
    (frontend_directory / "index.html").touch()
    settings = Settings(data_dir=tmp_path / "data")
    broken = DesktopServer(settings, frontend_directory, port=0, app_factory=failing_application)
    working = DesktopServer(
        settings, frontend_directory, port=0, app_factory=create_test_application
    )
    try:
        with pytest.raises(RuntimeError, match="initialization failed"):
            broken.start()
        working.start()
        wait_for_state(working, ServerState.RUNNING)
    finally:
        broken.close()
        working.close()


def test_phone_access_requires_explicit_start_option(
    controller: DesktopServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def phone_urls(port: int) -> tuple[str, ...]:
        return (f"http://192.168.1.40:{port}",)

    monkeypatch.setattr(DesktopServer, "_find_phone_urls", staticmethod(phone_urls))
    controller.start(allow_lan=True)
    wait_for_state(controller, ServerState.RUNNING)
    lan_status = controller.status
    assert lan_status.bound_host == "0.0.0.0"
    assert len(lan_status.phone_urls) == 1
    controller.close()
    controller.start()
    wait_for_state(controller, ServerState.RUNNING)
    local_status = controller.status
    assert local_status.bound_host == "127.0.0.1"
    assert local_status.phone_urls == ()


def test_phone_addresses_exclude_loopback_link_local_and_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def address_info(
        host: str, port: int | None, family: int, socket_type: int
    ) -> list[tuple[int, int, int, str, tuple[str, int]]]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))
            for address in ["127.0.0.1", "169.254.1.2", "192.168.1.40", "192.168.1.40"]
        ]

    monkeypatch.setattr(socket, "getaddrinfo", address_info)
    assert DesktopServer._find_phone_urls(8765) == ("http://192.168.1.40:8765",)


def test_stop_requested_during_startup_closes_the_server(tmp_path: Path) -> None:
    startup_entered = threading.Event()
    release_startup = threading.Event()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        startup_entered.set()
        while not release_startup.is_set():
            await asyncio.sleep(0.01)
        yield

    def slow_application(frontend_directory: Path, settings: Settings) -> FastAPI:
        return FastAPI(lifespan=lifespan)

    frontend_directory = tmp_path / "frontend"
    frontend_directory.mkdir()
    (frontend_directory / "index.html").touch()
    server = DesktopServer(
        Settings(data_dir=tmp_path / "data"),
        frontend_directory,
        port=0,
        app_factory=slow_application,
    )
    try:
        server.start()
        assert startup_entered.wait(timeout=3)
        server.request_stop()
        release_startup.set()
        assert server.wait_stopped(timeout=5)
        assert server.status.state == ServerState.STOPPED
    finally:
        release_startup.set()
        server.close()


def test_missing_frontend_does_not_start_a_server(tmp_path: Path) -> None:
    server = DesktopServer(
        Settings(data_dir=tmp_path / "data"),
        tmp_path / "missing",
        port=0,
        app_factory=create_test_application,
    )
    with pytest.raises(RuntimeError, match="compiled application is missing"):
        server.start()
    assert server.status.local_url is None
