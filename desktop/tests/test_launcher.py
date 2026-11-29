import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest
from shuttle_scholar.config import Settings
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.locking import DataDirectoryLock

from desktop.installation import InstallationService
from desktop.launcher import main, parse_arguments, run_headless, run_recovery, write_status
from desktop.server import DesktopServer, ServerState, ServerStatus


def test_status_reports_external_data_and_local_address(tmp_path: Path) -> None:
    status_file = tmp_path / "control" / "status.json"
    settings = Settings(data_dir=tmp_path / "data")
    write_status(
        status_file,
        ServerStatus(ServerState.RUNNING, "http://127.0.0.1:8765", (), "127.0.0.1", None),
        settings,
    )
    status = json.loads(status_file.read_text(encoding="utf-8"))
    assert status["state"] == "running"
    assert status["data_dir"] == str(settings.data_dir)
    assert status["data_mode"] == "sample"
    assert status["phone_urls"] == []
    assert list(status_file.parent.iterdir()) == [status_file]


def test_headless_run_does_not_overwrite_an_existing_status_file(tmp_path: Path) -> None:
    status_file = tmp_path / "existing.json"
    status_file.write_text("Keep this file", encoding="utf-8")
    controller = DesktopServer(Settings(data_dir=tmp_path / "data"), tmp_path / "frontend", port=0)
    with pytest.raises(ValueError, match="new status and stop file paths"):
        run_headless(controller, False, status_file, tmp_path / "stop")
    assert status_file.read_text(encoding="utf-8") == "Keep this file"
    assert controller.status.state == ServerState.STOPPED


@pytest.mark.parametrize(
    "arguments",
    [
        ["--restore", "saved.ssbackup"],
        ["--confirm-restore"],
        ["--backup", "saved.ssbackup", "--confirm-restore"],
        ["--backup", "saved.ssbackup", "--restore", "saved.ssbackup"],
        ["--backup", "saved.ssbackup", "--headless"],
        ["--backup", "saved.ssbackup", "--allow-lan"],
        ["--backup", "saved.ssbackup", "--port", "0"],
        ["--backup", "saved.ssbackup", "--frontend-dir", "frontend"],
        ["--backup", "saved.ssbackup", "--status-file", "status.json"],
        ["--backup", "saved.ssbackup", "--stop-file", "stop"],
        ["--result-file", "result.json"],
    ],
)
def test_recovery_rejects_missing_confirmation_and_server_options(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        parse_arguments(arguments)
    assert error.value.code == 2


@pytest.fixture
def recovery_settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data")
    database = Database(settings.database_path)
    try:
        database.initialize()
    finally:
        database.close()
    return settings


def test_cli_backup_and_restore_work_without_console_or_frontend(
    recovery_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("desktop.launcher.sys.stdout", None)
    monkeypatch.setattr("desktop.launcher.configure_logging", Mock())
    monkeypatch.setattr("desktop.launcher.DesktopServer", Mock(side_effect=AssertionError))
    backup_path = tmp_path / "export.ssbackup"
    backup_result = tmp_path / "backup.json"
    shared = ["--data-dir", str(recovery_settings.data_dir), "--data-mode", "sample"]
    assert main([*shared, "--backup", str(backup_path), "--result-file", str(backup_result)]) == 0
    archive_bytes = backup_path.read_bytes()
    assert json.loads(backup_result.read_text())["success"] is True
    with closing(sqlite3.connect(recovery_settings.database_path)) as connection:
        connection.execute("PRAGMA user_version = 42")
    restore_result = tmp_path / "restore.json"
    assert (
        main(
            [
                *shared,
                "--restore",
                str(backup_path),
                "--confirm-restore",
                "--result-file",
                str(restore_result),
            ]
        )
        == 0
    )
    result = json.loads(restore_result.read_text())
    assert result["operation"] == "restore"
    assert result["success"] is True
    assert Path(result["safety_backup"]).is_file()
    assert backup_path.read_bytes() == archive_bytes
    with closing(sqlite3.connect(recovery_settings.database_path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (0,)


def test_cli_reports_running_lock_failure_without_creating_archive(
    recovery_settings: Settings, tmp_path: Path
) -> None:
    archive = tmp_path / "locked.ssbackup"
    result_file = tmp_path / "result.json"
    lock = DataDirectoryLock(recovery_settings.data_dir)
    lock.acquire()
    try:
        assert run_recovery(recovery_settings, archive, False, result_file, None) == 1
    finally:
        lock.release()
    result = json.loads(result_file.read_text())
    assert result["success"] is False
    assert "using this data directory" in result["error"]
    assert not archive.exists()


def test_cli_reports_data_inside_bundle_without_creating_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed_directory = tmp_path / "application"
    monkeypatch.setattr(
        "desktop.launcher.application_directory", Mock(return_value=installed_directory)
    )
    result_file = tmp_path / "result.json"
    assert (
        main(
            [
                "--data-dir",
                str(installed_directory / "data"),
                "--backup",
                str(tmp_path / "export.ssbackup"),
                "--result-file",
                str(result_file),
            ]
        )
        == 1
    )
    result = json.loads(result_file.read_text())
    assert result["success"] is False
    assert "outside the application bundle" in result["error"]
    assert not installed_directory.exists()


@pytest.mark.parametrize("location", ["data", "bundle", "existing"])
def test_cli_refuses_unsafe_backup_destinations(
    recovery_settings: Settings, tmp_path: Path, location: str
) -> None:
    installed_directory = tmp_path / "application"
    installed_directory.mkdir()
    destinations = {
        "data": recovery_settings.data_dir / "unsafe.ssbackup",
        "bundle": installed_directory / "unsafe.ssbackup",
        "existing": tmp_path / "existing.ssbackup",
    }
    archive = destinations[location]
    if location == "existing":
        archive.write_text("Keep this backup")
    result_file = tmp_path / "result.json"
    assert run_recovery(recovery_settings, archive, False, result_file, installed_directory) == 1
    assert json.loads(result_file.read_text())["success"] is False
    if location == "existing":
        assert archive.read_text() == "Keep this backup"
    else:
        assert not archive.exists()


def test_existing_result_file_prevents_restore_before_data_changes(
    recovery_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("desktop.launcher.sys.stdout", None)
    error_dialog = Mock()
    monkeypatch.setattr("tkinter.messagebox.showerror", error_dialog)
    result_file = tmp_path / "existing.json"
    result_file.write_text("Keep this result")
    original_database = recovery_settings.database_path.read_bytes()
    assert (
        run_recovery(recovery_settings, tmp_path / "missing.ssbackup", True, result_file, None) == 1
    )
    assert result_file.read_text() == "Keep this result"
    assert recovery_settings.database_path.read_bytes() == original_database
    error_dialog.assert_not_called()


@pytest.mark.parametrize("destination", ["backup", "result"])
def test_recovery_protects_entire_managed_installation_container(
    recovery_settings: Settings, tmp_path: Path, destination: str
) -> None:
    bundle_name = "ShuttleScholar.app" if sys.platform == "darwin" else "ShuttleScholar"
    source = tmp_path / "download" / bundle_name
    executable = (
        source / "Contents" / "MacOS" / "ShuttleScholar"
        if sys.platform == "darwin"
        else source / "ShuttleScholar.exe"
    )
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test package")
    target = tmp_path / "installed"
    InstallationService(source, recovery_settings.data_dir).install(target)
    archive = (target if destination == "backup" else tmp_path) / "saved.ssbackup"
    result = (target if destination == "result" else tmp_path) / "result.json"
    assert run_recovery(recovery_settings, archive, False, result, target / bundle_name) == 1
    assert not archive.exists()
    if destination == "result":
        assert not result.exists()
    else:
        assert json.loads(result.read_text())["success"] is False
