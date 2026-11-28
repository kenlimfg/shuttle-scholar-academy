import ipaddress
import logging
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

import uvicorn
from fastapi import FastAPI
from shuttle_scholar.config import Settings

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


class ServerState(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ServerStatus:
    state: ServerState
    local_url: str | None
    phone_urls: tuple[str, ...]
    bound_host: str | None
    error: str | None


class DataDirectoryLock:
    def __init__(self, data_directory: Path) -> None:
        self._path = data_directory / "desktop.lock"
        self._file: BinaryIO | None = None

    def acquire(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        lock_file = self._path.open("a+b")
        try:
            if lock_file.seek(0, 2) == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            lock_file.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            lock_file.close()
            raise RuntimeError(
                "Another application is already using this data directory. "
                "Stop it before starting another copy."
            ) from error
        self._file = lock_file

    def release(self) -> None:
        if self._file is None:
            return
        try:
            self._file.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None


class DesktopServer:
    def __init__(
        self,
        settings: Settings,
        frontend_directory: Path,
        port: int = 8765,
        app_factory: Callable[[Path, Settings], FastAPI] | None = None,
    ) -> None:
        if not 0 <= port <= 65535:
            raise ValueError("The port must be between 0 and 65535.")
        self.settings = settings
        self._frontend_directory = frontend_directory
        self._requested_port = port
        self._app_factory = app_factory or self._create_application
        self._mutex = threading.Lock()
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None
        self._state = ServerState.STOPPED
        self._error: str | None = None
        self._stop_requested = False
        self._bound_host: str | None = None
        self._local_url: str | None = None
        self._phone_urls: tuple[str, ...] = ()

    @staticmethod
    def _create_application(frontend_directory: Path, settings: Settings) -> FastAPI:
        from shuttle_scholar.main import create_app

        return create_app(static_directory=frontend_directory, settings=settings)

    @property
    def status(self) -> ServerStatus:
        with self._mutex:
            if (
                self._state == ServerState.STARTING
                and self._server is not None
                and self._server.started
            ):
                self._state = ServerState.RUNNING
            running = self._state == ServerState.RUNNING
            return ServerStatus(
                state=self._state,
                local_url=self._local_url if running else None,
                phone_urls=self._phone_urls if running else (),
                bound_host=self._bound_host,
                error=self._error,
            )

    def start(self, allow_lan: bool = False) -> None:
        with self._mutex:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("The application is already running or stopping.")
            if not (self._frontend_directory / "index.html").is_file():
                self._state = ServerState.FAILED
                self._error = "The compiled application is missing. Build it before starting."
                raise RuntimeError(self._error)

            directory_lock = DataDirectoryLock(self.settings.data_dir)
            listener: socket.socket | None = None
            try:
                directory_lock.acquire()
                listener = self._bind_listener(allow_lan)
                port = int(listener.getsockname()[1])
                application = self._app_factory(self._frontend_directory, self.settings)
                configuration = uvicorn.Config(
                    application,
                    loop="asyncio",
                    http="h11",
                    ws="none",
                    lifespan="on",
                    log_config=None,
                    access_log=False,
                    proxy_headers=False,
                    timeout_graceful_shutdown=5,
                )
                server = uvicorn.Server(configuration)
                self._server = server
                self._state = ServerState.STARTING
                self._error = None
                self._stop_requested = False
                self._bound_host = "0.0.0.0" if allow_lan else "127.0.0.1"
                self._local_url = f"http://127.0.0.1:{port}"
                self._phone_urls = self._find_phone_urls(port) if allow_lan else ()
                self._thread = threading.Thread(
                    target=self._run_server,
                    args=(server, listener, directory_lock),
                    name="shuttle-scholar-server",
                    daemon=True,
                )
                self._thread.start()
            except Exception as error:
                if listener is not None:
                    listener.close()
                directory_lock.release()
                self._state = ServerState.FAILED
                self._error = str(error)
                self._server = None
                self._thread = None
                raise

    def request_stop(self) -> None:
        with self._mutex:
            self._stop_requested = True
            if self._thread is None or not self._thread.is_alive():
                self._state = ServerState.STOPPED
                return
            self._state = ServerState.STOPPING
            if self._server is not None:
                self._server.should_exit = True

    def wait_stopped(self, timeout: float = 10.0) -> bool:
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    def close(self) -> None:
        self.request_stop()
        if not self.wait_stopped():
            raise TimeoutError("The application did not finish stopping within ten seconds.")

    def _bind_listener(self, allow_lan: bool) -> socket.socket:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform == "win32":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("0.0.0.0" if allow_lan else "127.0.0.1", self._requested_port))
            listener.listen(128)
            listener.setblocking(False)
        except OSError:
            listener.close()
            raise
        return listener

    def _run_server(
        self,
        server: uvicorn.Server,
        listener: socket.socket,
        directory_lock: DataDirectoryLock,
    ) -> None:
        failure: str | None = None
        try:
            server.run(sockets=[listener])
            if not server.started and not self._stop_requested:
                failure = "The server could not start. See desktop.log in the data directory."
        except (Exception, SystemExit) as error:
            logging.getLogger(__name__).exception("Desktop server failed")
            failure = str(error) or "The server exited unexpectedly."
        finally:
            listener.close()
            directory_lock.release()
            with self._mutex:
                self._server = None
                if self._stop_requested:
                    self._state = ServerState.STOPPED
                else:
                    self._state = ServerState.FAILED
                    self._error = failure or "The server stopped unexpectedly."

    @staticmethod
    def _find_phone_urls(port: int) -> tuple[str, ...]:
        try:
            addresses = socket.getaddrinfo(
                socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM
            )
        except OSError:
            return ()
        phone_addresses: set[str] = set()
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local):
                phone_addresses.add(str(ip))
        return tuple(f"http://{address}:{port}" for address in sorted(phone_addresses))
