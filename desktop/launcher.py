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
from shuttle_scholar.persistence.recovery import RecoveryService

import desktop
from desktop.installation import (
    DataRetention,
    installation_lock,
    installed_data_directory,
    protected_application_directory,
)
from desktop.installation_commands import run_installation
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
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--headless", action="store_true", help="Run without the launcher window.")
    actions.add_argument("--backup", type=Path, help="Save a new .ssbackup archive while stopped.")
    actions.add_argument("--restore", type=Path, help="Restore a .ssbackup archive while stopped.")
    actions.add_argument("--install", type=Path, help="Install into a dedicated new directory.")
    actions.add_argument("--uninstall", type=Path, help="Remove a managed installation.")
    parser.add_argument("--upgrade", action="store_true", help="Replace an existing installation.")
    parser.add_argument("--data-retention", choices=[choice.value for choice in DataRetention])
    parser.add_argument(
        "--confirm-restore", action="store_true", help="Confirm replacing current data."
    )
    parser.add_argument(
        "--result-file", type=Path, help="New external JSON result path for a management action."
    )
    parser.add_argument("--allow-lan", action="store_true", help="Allow phones on a trusted LAN.")
    parser.add_argument("--port", type=int)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--data-mode", choices=[mode.value for mode in DataMode])
    parser.add_argument(
        "--frontend-dir", type=Path, help="Override the compiled frontend directory."
    )
    parser.add_argument("--status-file", type=Path, help="New JSON status path for a headless run.")
    parser.add_argument("--stop-file", type=Path, help="Create this file to stop a headless run.")
    options = parser.parse_args(arguments)
    recovery = options.backup is not None or options.restore is not None
    installation = options.install is not None or options.uninstall is not None
    if (recovery or installation) and (
        options.allow_lan
        or options.port is not None
        or options.frontend_dir is not None
        or options.status_file is not None
        or options.stop_file is not None
    ):
        parser.error("management actions cannot be combined with server options")
    if options.upgrade and options.install is None:
        parser.error("--upgrade requires --install")
    if options.uninstall is not None and options.data_retention is None:
        parser.error("--uninstall requires an explicit --data-retention keep or delete choice")
    if options.data_retention is not None and options.uninstall is None:
        parser.error("--data-retention requires --uninstall")
    if options.restore is not None and not options.confirm_restore:
        parser.error("--restore requires --confirm-restore because it replaces current data")
    if options.confirm_restore and options.restore is None:
        parser.error("--confirm-restore requires --restore")
    if options.result_file is not None and not (recovery or installation):
        parser.error("--result-file requires a management action")
    if options.headless and (options.status_file is None or options.stop_file is None):
        parser.error("--headless requires --status-file and --stop-file")
    if not options.headless and (options.status_file is not None or options.stop_file is not None):
        parser.error("--status-file and --stop-file require --headless")
    return options


def run_recovery(
    settings: Settings,
    path: Path,
    restore: bool,
    result_file: Path | None,
    installed_directory: Path | None,
) -> int:
    path = path.expanduser().resolve()
    installed_directory = protected_application_directory(installed_directory)
    result: dict[str, object] = {
        "operation": "restore" if restore else "backup",
        "success": False,
        "path": str(path),
        "safety_backup": None,
        "error": None,
    }
    result_stream = None
    try:
        if result_file is not None:
            result_file = result_file.expanduser().resolve()
            if result_file.is_relative_to(settings.data_dir.resolve()) or (
                installed_directory is not None and result_file.is_relative_to(installed_directory)
            ):
                raise ValueError(
                    "Save recovery results outside the data and application directories."
                )
            if result_file == path:
                raise ValueError("The result file and backup archive need different paths.")
            result_stream = result_file.open("x", encoding="utf-8")
        if installed_directory is not None and settings.data_dir.resolve().is_relative_to(
            installed_directory
        ):
            raise ValueError("Store application data outside the application bundle.")
        if (
            not restore
            and installed_directory is not None
            and path.is_relative_to(installed_directory)
        ):
            raise ValueError("Save backups outside the application bundle.")
        recovery = RecoveryService(settings)
        if restore:
            safety_backup = recovery.restore_backup(path)
            result["safety_backup"] = str(safety_backup) if safety_backup is not None else None
        else:
            recovery.create_backup(path)
        result["success"] = True
    except Exception as error:
        logging.getLogger(__name__).exception("Desktop recovery failed")
        result["error"] = str(error)
    finally:
        if result_stream is not None:
            with result_stream:
                json.dump(result, result_stream)
    if sys.stdout is not None:
        print(json.dumps(result))
    elif result_file is None:
        from tkinter import messagebox

        if result["success"]:
            message = f"{'Restored' if restore else 'Saved backup'}: {path}"
            if result["safety_backup"] is not None:
                message += f"\nPrevious data recovery copy: {result['safety_backup']}"
            messagebox.showinfo("Recovery completed", message)
        else:
            messagebox.showerror("Recovery failed", str(result["error"]))
    return 0 if result["success"] else 1


def main(arguments: Sequence[str] | None = None) -> int:
    options = parse_arguments(arguments)
    installed_directory = application_directory()
    bundle_lock = None
    settings: Settings | None = None
    try:
        settings = Settings.from_environment()
        bundle_lock = (
            installation_lock(installed_directory) if installed_directory is not None else None
        )
        if bundle_lock is not None:
            bundle_lock.acquire()
        saved_data = (
            installed_data_directory(installed_directory)
            if installed_directory is not None
            else None
        )
        if saved_data is not None:
            settings = replace(settings, data_dir=saved_data)
        if options.data_dir is not None:
            configured_data = options.data_dir.expanduser().resolve()
            if saved_data is not None and configured_data != saved_data:
                raise ValueError("Use the data directory recorded for this installation.")
            settings = replace(settings, data_dir=configured_data)
        if options.data_mode is not None:
            settings = replace(settings, data_mode=DataMode(options.data_mode))
        return run_application(options, settings, installed_directory)
    except Exception as error:
        return report_startup_failure(options, installed_directory, settings, error)
    finally:
        if bundle_lock is not None:
            bundle_lock.release()


def report_startup_failure(
    options: argparse.Namespace,
    installed_directory: Path | None,
    settings: Settings | None,
    error: Exception,
) -> int:
    operation = next(
        (
            name
            for name in ("backup", "restore", "install", "uninstall")
            if getattr(options, name) is not None
        ),
        "start",
    )
    result: dict[str, object] = {"operation": operation, "success": False, "error": str(error)}
    if options.result_file is not None:
        try:
            destination = options.result_file.expanduser().resolve()
            protected = [settings.data_dir.resolve()] if settings is not None else []
            if options.data_dir is not None:
                protected.append(options.data_dir.expanduser().resolve())
            if installed_directory is not None:
                boundary = (
                    installed_directory.parent
                    if (installed_directory.parent / "installation.json").exists()
                    else installed_directory
                )
                protected.append(boundary.resolve())
                saved_data = installed_data_directory(installed_directory)
                if saved_data is not None:
                    protected.append(saved_data)
            for action in (options.install, options.uninstall):
                if action is not None:
                    protected.append(action.expanduser().resolve())
            if any(destination.is_relative_to(path) for path in protected):
                raise ValueError("Save results outside the data and application directories.")
            for archive in (options.backup, options.restore):
                if archive is not None and destination == archive.expanduser().resolve():
                    raise ValueError("The result file and backup archive need different paths.")
            with destination.open("x", encoding="utf-8") as stream:
                json.dump(result, stream)
        except (OSError, ValueError):
            pass
    if sys.stdout is not None:
        print(json.dumps(result))
    elif options.result_file is None and not options.headless:
        from tkinter import messagebox

        messagebox.showerror("Unable to start", str(error))
    return 1


def run_application(
    options: argparse.Namespace, settings: Settings, installed_directory: Path | None
) -> int:
    if options.install is not None or options.uninstall is not None:
        return run_installation(
            installed_directory,
            settings.data_dir,
            options.uninstall if options.uninstall is not None else options.install,
            uninstall=options.uninstall is not None,
            upgrade=options.upgrade,
            retention=DataRetention(options.data_retention) if options.data_retention else None,
            result_file=options.result_file,
        )
    if options.backup is not None or options.restore is not None:
        return run_recovery(
            settings,
            options.restore if options.restore is not None else options.backup,
            restore=options.restore is not None,
            result_file=options.result_file,
            installed_directory=installed_directory,
        )
    if installed_directory is not None and settings.data_dir.resolve().is_relative_to(
        installed_directory
    ):
        raise ValueError("Store application data outside the application bundle.")
    configure_logging(settings.data_dir)
    controller = DesktopServer(
        settings=settings,
        frontend_directory=(options.frontend_dir or frontend_directory()).resolve(),
        port=options.port if options.port is not None else 8765,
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

        LauncherWindow(
            controller, allow_lan=options.allow_lan, installed_directory=installed_directory
        ).run()
        return 0
    except Exception:
        logging.getLogger(__name__).exception("Desktop launcher failed")
        return 1
    finally:
        controller.close()


if __name__ == "__main__":
    raise SystemExit(main())
