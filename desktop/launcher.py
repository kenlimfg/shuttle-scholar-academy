import argparse
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path

from shuttle_scholar.config import DataMode, Settings

import desktop
from desktop.server import DesktopServer, ServerState, ServerStatus


def frontend_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(desktop.__file__).resolve().parent / "assets"
    return (
        Path(__file__).resolve().parent.parent
        / "frontend"
        / "dist"
        / "shuttle-scholar-academy"
        / "browser"
    )


def application_directory() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    executable = Path(sys.executable).resolve()
    for parent in executable.parents:
        if parent.suffix == ".app":
            return parent
    return executable.parent


def configure_logging(data_directory: Path) -> None:
    data_directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        data_directory / "desktop.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[handler],
        force=True,
    )


def write_status(path: Path, status: ServerStatus, settings: Settings) -> None:
    payload = {
        "pid": os.getpid(),
        "state": status.state.value,
        "local_url": status.local_url,
        "phone_urls": status.phone_urls,
        "bound_host": status.bound_host,
        "error": status.error,
        "data_dir": str(settings.data_dir),
        "data_mode": settings.data_mode.value,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(payload, temporary_file)
            temporary_file.flush()
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def run_headless(
    controller: DesktopServer,
    allow_lan: bool,
    status_file: Path,
    stop_file: Path,
) -> int:
    if status_file.exists() or stop_file.exists():
        raise ValueError("Use new status and stop file paths for each headless launch.")
    previous_status: ServerStatus | None = None
    try:
        controller.start(allow_lan=allow_lan)
        while not stop_file.exists():
            status = controller.status
            if status != previous_status:
                write_status(status_file, status, controller.settings)
                previous_status = status
            if status.state == ServerState.FAILED:
                return 1
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    except Exception:
        write_status(status_file, controller.status, controller.settings)
        raise
    finally:
        controller.close()
        write_status(status_file, controller.status, controller.settings)
    return 0


def parse_arguments(arguments: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the local Shuttle Scholar application.")
    parser.add_argument("--headless", action="store_true", help="Run without the launcher window.")
    parser.add_argument("--allow-lan", action="store_true", help="Allow phones on a trusted LAN.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--data-mode", choices=[mode.value for mode in DataMode])
    parser.add_argument(
        "--frontend-dir", type=Path, help="Override the compiled frontend directory."
    )
    parser.add_argument("--status-file", type=Path, help="New JSON status path for a headless run.")
    parser.add_argument("--stop-file", type=Path, help="Create this file to stop a headless run.")
    options = parser.parse_args(arguments)
    if options.headless and (options.status_file is None or options.stop_file is None):
        parser.error("--headless requires --status-file and --stop-file")
    if not options.headless and (options.status_file is not None or options.stop_file is not None):
        parser.error("--status-file and --stop-file require --headless")
    return options


def main(arguments: Sequence[str] | None = None) -> int:
    options = parse_arguments(arguments)
    settings = Settings.from_environment()
    if options.data_dir is not None:
        settings = replace(settings, data_dir=options.data_dir.expanduser().resolve())
    if options.data_mode is not None:
        settings = replace(settings, data_mode=DataMode(options.data_mode))
    installed_directory = application_directory()
    if installed_directory is not None and settings.data_dir.resolve().is_relative_to(
        installed_directory
    ):
        raise ValueError("Store application data outside the application bundle.")
    configure_logging(settings.data_dir)
    controller = DesktopServer(
        settings=settings,
        frontend_directory=(options.frontend_dir or frontend_directory()).resolve(),
        port=options.port,
    )
    try:
        if options.headless:
            return run_headless(
                controller,
                allow_lan=options.allow_lan,
                status_file=options.status_file.resolve(),
                stop_file=options.stop_file.resolve(),
            )
        from desktop.window import LauncherWindow

        LauncherWindow(controller, allow_lan=options.allow_lan).run()
        return 0
    except Exception:
        logging.getLogger(__name__).exception("Desktop launcher failed")
        return 1
    finally:
        controller.close()


if __name__ == "__main__":
    raise SystemExit(main())
