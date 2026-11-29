import logging
import queue
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest.mock import Mock

import pytest
from shuttle_scholar.config import Settings

from desktop.server import ServerState, ServerStatus
from desktop.window import LauncherWindow


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LauncherWindow:
    monkeypatch.setattr("desktop.window.tk.Tk", Mock())
    monkeypatch.setattr("desktop.window.tk.StringVar", Mock())
    monkeypatch.setattr("desktop.window.tk.BooleanVar", Mock())
    monkeypatch.setattr(LauncherWindow, "_build_window", Mock())
    controller = Mock()
    controller.settings = Settings(data_dir=tmp_path / "data")
    controller.status = ServerStatus(ServerState.STOPPED, None, (), None, None)
    launcher = LauncherWindow.__new__(LauncherWindow)
    for name in (
        "_start_button",
        "_open_button",
        "_stop_button",
        "_lan_checkbox",
        "_backup_button",
        "_restore_button",
        "_installation_button",
    ):
        monkeypatch.setattr(launcher, name, Mock(), raising=False)
    LauncherWindow.__init__(launcher, controller)
    return launcher


@pytest.mark.parametrize("confirmed", [False, True])
def test_restore_requires_explicit_confirmation(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, confirmed: bool
) -> None:
    begin = Mock()
    monkeypatch.setattr(window, "_begin_recovery", begin)
    monkeypatch.setattr(
        "desktop.window.filedialog.askopenfilename", Mock(return_value="x.ssbackup")
    )
    confirmation = Mock(return_value=confirmed)
    monkeypatch.setattr("desktop.window.messagebox.askyesno", confirmation)
    window._restore()
    assert confirmation.call_args.kwargs["default"] == "no"
    if confirmed:
        begin.assert_called_once_with(Path("x.ssbackup"), restore=True)
    else:
        begin.assert_not_called()


@pytest.mark.parametrize("state", [ServerState.STARTING, ServerState.RUNNING, ServerState.STOPPING])
def test_running_server_disables_recovery_and_prevents_file_selection(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, state: ServerState
) -> None:
    monkeypatch.setattr(window._controller, "status", ServerStatus(state, None, (), None, None))
    backup_dialog = Mock()
    restore_dialog = Mock()
    monkeypatch.setattr("desktop.window.filedialog.asksaveasfilename", backup_dialog)
    monkeypatch.setattr("desktop.window.filedialog.askopenfilename", restore_dialog)
    backup_button = Mock()
    restore_button = Mock()
    monkeypatch.setattr(window, "_backup_button", backup_button)
    monkeypatch.setattr(window, "_restore_button", restore_button)
    window._refresh()
    window._backup()
    window._restore()
    backup_button.configure.assert_called_once_with(state="disabled")
    restore_button.configure.assert_called_once_with(state="disabled")
    backup_dialog.assert_not_called()
    restore_dialog.assert_not_called()


def test_recovery_keeps_window_open_and_start_disabled_until_worker_finishes(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    worker = Mock()
    monkeypatch.setattr("desktop.window.threading.Thread", Mock(return_value=worker))
    show_info = Mock()
    monkeypatch.setattr("desktop.window.messagebox.showinfo", show_info)
    host = Mock()
    monkeypatch.setattr(window, "_window", host)
    start_button = Mock()
    monkeypatch.setattr(window, "_start_button", start_button)
    window._begin_recovery(tmp_path / "saved.ssbackup", restore=False)
    worker.start.assert_called_once()
    window._refresh()
    start_button.configure.assert_called_once_with(state="disabled")
    window._close()
    window._refresh()
    assert window._recovering
    host.destroy.assert_not_called()
    assert isinstance(window._recovery_results, queue.SimpleQueue)
    window._recovery_results.put((True, "Saved backup"))
    window._refresh()
    assert not window._recovering
    show_info.assert_called_once()
    host.destroy.assert_called_once()


def test_recovery_error_is_reported_and_does_not_leave_controls_disabled(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recovery = Mock()
    recovery.restore_backup.side_effect = ValueError("The backup checksum does not match.")
    monkeypatch.setattr("desktop.window.RecoveryService", Mock(return_value=recovery))
    show_error = Mock()
    monkeypatch.setattr("desktop.window.messagebox.showerror", show_error)
    backup_button = Mock()
    monkeypatch.setattr(window, "_backup_button", backup_button)
    window._recovering = True
    window._run_recovery(tmp_path / "bad.ssbackup", restore=True)
    window._refresh()
    assert not window._recovering
    assert "checksum" in show_error.call_args.args[1]
    backup_button.configure.assert_called_once_with(state="normal")


def test_backup_inside_bundle_is_rejected_before_starting_worker(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    worker = Mock()
    show_error = Mock()
    monkeypatch.setattr("desktop.window.threading.Thread", worker)
    monkeypatch.setattr("desktop.window.messagebox.showerror", show_error)
    window._installed_directory = tmp_path
    window._begin_recovery(tmp_path / "bad.ssbackup", restore=False)
    assert not window._recovering
    assert "outside the application bundle" in show_error.call_args.args[1]
    worker.assert_not_called()


def test_manage_installation_closes_log_before_deletion_and_restores_logging(
    window: LauncherWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data = window._controller.settings.data_dir
    data.mkdir()
    log_path = data / "desktop.log"
    handler = RotatingFileHandler(log_path)
    logger = logging.getLogger()
    logger.addHandler(handler)
    window._installed_directory = tmp_path / "bundle"

    def manage() -> None:
        assert window._recovering
        assert handler.stream is None
        assert handler not in logger.handlers
        log_path.unlink()

    installation_window = Mock()
    installation_window.run.side_effect = manage
    monkeypatch.setattr(
        "desktop.installation_window.InstallationWindow", Mock(return_value=installation_window)
    )
    restore_logging = Mock()
    monkeypatch.setattr("desktop.launcher.configure_logging", restore_logging)
    try:
        window._manage_installation()
        assert not window._recovering
        restore_logging.assert_called_once_with(data)
        assert not log_path.exists()
    finally:
        logger.removeHandler(handler)
        handler.close()
