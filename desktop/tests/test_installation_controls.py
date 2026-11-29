import json
import queue
from pathlib import Path
from unittest.mock import Mock

import pytest
from shuttle_scholar.config import Settings

from desktop.installation import DataRetention
from desktop.installation_commands import run_installation
from desktop.installation_window import InstallationWindow
from desktop.launcher import main, parse_arguments


@pytest.mark.parametrize(
    "arguments",
    [
        ["--uninstall", "installed"],
        ["--data-retention", "keep"],
        ["--install", "installed", "--data-retention", "delete"],
        ["--upgrade"],
        ["--uninstall", "installed", "--data-retention", "keep", "--upgrade"],
        ["--install", "installed", "--headless"],
        ["--install", "installed", "--allow-lan"],
        ["--install", "installed", "--port", "0"],
        ["--install", "installed", "--frontend-dir", "frontend"],
        ["--uninstall", "installed", "--data-retention", "delete", "--confirm-restore"],
    ],
)
def test_installation_cli_requires_a_scoped_action_and_retention(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        parse_arguments(arguments)
    assert error.value.code == 2


def test_installation_cli_reports_executable_without_starting_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "installed"
    data = tmp_path / "data"
    result = tmp_path / "result.json"
    executable = target / "ShuttleScholar.exe"
    service = Mock()
    service.install.return_value = executable
    monkeypatch.setattr("desktop.launcher.application_directory", Mock(return_value=source))
    monkeypatch.setattr("desktop.launcher.installation_lock", Mock(return_value=None))
    monkeypatch.setattr("desktop.launcher.installed_data_directory", Mock(return_value=None))
    factory = Mock(return_value=service)
    monkeypatch.setattr("desktop.installation_commands.InstallationService", factory)
    monkeypatch.setattr("desktop.launcher.DesktopServer", Mock(side_effect=AssertionError))
    monkeypatch.setattr("desktop.installation_commands.sys.stdout", None)
    assert (
        main(
            [
                "--install",
                str(target),
                "--upgrade",
                "--data-dir",
                str(data),
                "--result-file",
                str(result),
            ]
        )
        == 0
    )
    factory.assert_called_once_with(source, data)
    service.install.assert_called_once_with(target, upgrade=True)
    assert json.loads(result.read_text())["executable"] == str(executable)


@pytest.mark.parametrize("retention", [DataRetention.KEEP, DataRetention.DELETE])
def test_uninstall_dispatch_preserves_explicit_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, retention: DataRetention
) -> None:
    service = Mock()
    monkeypatch.setattr(
        "desktop.installation_commands.InstallationService", Mock(return_value=service)
    )
    target = tmp_path / "installed"
    assert (
        run_installation(
            tmp_path / "source",
            tmp_path / "data",
            target,
            uninstall=True,
            retention=retention,
            result_file=tmp_path / "result.json",
        )
        == 0
    )
    service.uninstall.assert_called_once_with(target, retention)


@pytest.mark.parametrize("location", ["source", "data", "installed", "existing"])
def test_unsafe_result_path_refuses_installation_without_modal_or_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, location: str
) -> None:
    service = Mock()
    modal = Mock()
    monkeypatch.setattr("desktop.installation_commands.InstallationService", service)
    monkeypatch.setattr("desktop.installation_commands.sys.stdout", None)
    monkeypatch.setattr("tkinter.messagebox.showerror", modal)
    result = tmp_path / location / "result.json"
    result.parent.mkdir()
    if location == "existing":
        result.write_text("Preserve this result")
    assert (
        run_installation(
            tmp_path / "source",
            tmp_path / "data",
            tmp_path / "installed",
            result_file=result,
        )
        == 1
    )
    service.assert_not_called()
    modal.assert_not_called()
    if location == "existing":
        assert result.read_text() == "Preserve this result"


def test_installed_launch_uses_recorded_data_and_holds_lock_for_entire_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "installed" / "ShuttleScholar"
    data = tmp_path / "saved-data"
    lock = Mock()
    monkeypatch.setattr("desktop.launcher.application_directory", Mock(return_value=bundle))
    monkeypatch.setattr("desktop.launcher.installation_lock", Mock(return_value=lock))
    monkeypatch.setattr("desktop.launcher.installed_data_directory", Mock(return_value=data))
    monkeypatch.setenv("SHUTTLE_DATA_DIR", str(tmp_path / "wrong-data"))

    def run(options: object, settings: Settings, installed_directory: Path) -> int:
        assert settings.data_dir == data
        assert installed_directory == bundle
        lock.acquire.assert_called_once()
        lock.release.assert_not_called()
        return 0

    monkeypatch.setattr("desktop.launcher.run_application", run)
    assert main([]) == 0
    lock.release.assert_called_once()


def test_installed_launch_refuses_data_override_and_releases_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = Mock()
    monkeypatch.setattr("desktop.launcher.application_directory", Mock(return_value=tmp_path))
    monkeypatch.setattr("desktop.launcher.installation_lock", Mock(return_value=lock))
    monkeypatch.setattr(
        "desktop.launcher.installed_data_directory", Mock(return_value=tmp_path / "recorded-data")
    )
    assert main(["--data-dir", str(tmp_path / "other-data")]) == 1
    lock.release.assert_called_once()


def test_installed_recovery_lock_error_reports_json_without_modal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = Mock()
    lock.acquire.side_effect = RuntimeError("Another application is using the installation")
    monkeypatch.setattr(
        "desktop.launcher.application_directory", Mock(return_value=tmp_path / "bundle")
    )
    monkeypatch.setattr("desktop.launcher.installation_lock", Mock(return_value=lock))
    monkeypatch.setattr("desktop.launcher.sys.stdout", None)
    modal = Mock()
    monkeypatch.setattr("tkinter.messagebox.showerror", modal)
    result = tmp_path / "failure.json"
    assert (
        main(
            [
                "--backup",
                str(tmp_path / "backup.ssbackup"),
                "--data-dir",
                str(tmp_path / "data"),
                "--result-file",
                str(result),
            ]
        )
        == 1
    )
    payload = json.loads(result.read_text())
    assert payload["operation"] == "backup"
    assert payload["success"] is False
    assert "using the installation" in payload["error"]
    modal.assert_not_called()


@pytest.mark.parametrize("result_location", ["data", "archive"])
def test_installed_lock_error_rejects_protected_result_locations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result_location: str
) -> None:
    lock = Mock()
    lock.acquire.side_effect = RuntimeError("Another application is using the installation")
    monkeypatch.setattr(
        "desktop.launcher.application_directory", Mock(return_value=tmp_path / "bundle")
    )
    monkeypatch.setattr("desktop.launcher.installation_lock", Mock(return_value=lock))
    recorded_data = tmp_path / "recorded-data"
    recorded_data.mkdir()
    monkeypatch.setattr(
        "desktop.launcher.installed_data_directory", Mock(return_value=recorded_data)
    )
    archive = tmp_path / "saved.ssbackup"
    result = recorded_data / "failure.json" if result_location == "data" else archive
    assert main(["--backup", str(archive), "--result-file", str(result)]) == 1
    assert not result.exists()


@pytest.fixture
def window(tmp_path: Path) -> InstallationWindow:
    instance = InstallationWindow.__new__(InstallationWindow)
    instance._source_bundle = tmp_path / "ShuttleScholar"
    instance._data_directory = tmp_path / "data"
    instance._window = Mock()
    instance._busy = False
    instance._results = queue.SimpleQueue()
    instance._status = Mock()
    instance._install_button = Mock()
    instance._upgrade_button = Mock()
    instance._uninstall_button = Mock()
    return instance


@pytest.mark.parametrize("confirmed", [False, True])
def test_gui_install_requires_confirmation_and_uses_dedicated_child(
    window: InstallationWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, confirmed: bool
) -> None:
    monkeypatch.setattr(
        "desktop.installation_window.filedialog.askdirectory", Mock(return_value=str(tmp_path))
    )
    confirmation = Mock(return_value=confirmed)
    monkeypatch.setattr("desktop.installation_window.messagebox.askyesno", confirmation)
    begin = Mock()
    monkeypatch.setattr(window, "_begin", begin)
    window._install()
    assert confirmation.call_args.kwargs["default"] == "no"
    if confirmed:
        begin.assert_called_once_with(
            tmp_path / "ShuttleScholarInstallation", window._data_directory
        )
    else:
        begin.assert_not_called()


def test_gui_keeps_window_open_while_working_and_recovers_after_failure(
    window: InstallationWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    service = Mock()
    service.install.side_effect = OSError("Cannot replace this file")
    monkeypatch.setattr(
        "desktop.installation_window.InstallationService", Mock(return_value=service)
    )
    show_error = Mock()
    monkeypatch.setattr("desktop.installation_window.messagebox.showerror", show_error)
    window._busy = True
    window._close()
    host = Mock(wraps=window._window)
    monkeypatch.setattr(window, "_window", host)
    window._close()
    host.destroy.assert_not_called()
    window._run_operation(tmp_path / "target", window._data_directory, True, None)
    window._refresh()
    assert not window._busy
    assert "Cannot replace" in show_error.call_args.args[1]
    window._close()
    host.destroy.assert_called_once()


@pytest.mark.parametrize(
    ("choice", "confirmed", "expected"),
    [
        ("", True, None),
        ("delete", False, None),
        ("keep", False, DataRetention.KEEP),
        ("delete", True, DataRetention.DELETE),
    ],
)
def test_gui_uninstall_requires_retention_and_confirmation_before_dispatch(
    window: InstallationWindow,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    choice: str,
    confirmed: bool,
    expected: DataRetention | None,
) -> None:
    target = tmp_path / "installed"
    recorded_data = tmp_path / "recorded-data"
    monkeypatch.setattr(
        window, "_existing_installation", Mock(return_value=(target, recorded_data))
    )
    monkeypatch.setattr("desktop.installation_window.tk.Toplevel", Mock())
    for name in ("Frame", "Label", "Radiobutton"):
        monkeypatch.setattr(f"desktop.installation_window.ttk.{name}", Mock())
    variable = Mock()
    variable.get.return_value = choice
    monkeypatch.setattr("desktop.installation_window.tk.StringVar", Mock(return_value=variable))
    monkeypatch.setattr("desktop.installation_window.messagebox.showinfo", Mock())
    confirmation = Mock(return_value=confirmed)
    monkeypatch.setattr("desktop.installation_window.messagebox.askyesno", confirmation)
    buttons = Mock()
    monkeypatch.setattr("desktop.installation_window.ttk.Button", buttons)
    begin = Mock()
    monkeypatch.setattr(window, "_begin", begin)
    window._uninstall()
    uninstall = next(
        call.kwargs["command"]
        for call in buttons.call_args_list
        if call.kwargs.get("text") == "Uninstall"
    )
    uninstall()
    if expected is None:
        begin.assert_not_called()
    else:
        begin.assert_called_once_with(target, recorded_data, retention=expected)
    if choice == "delete":
        assert confirmation.call_args.kwargs["default"] == "no"
