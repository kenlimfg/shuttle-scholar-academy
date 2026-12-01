import sys
from pathlib import Path
from typing import cast
from unittest.mock import Mock

import pytest
from shuttle_scholar.config import Settings

from desktop.installation import MANIFEST_NAME, InstallationManifest
from desktop.server import ServerState, ServerStatus
from desktop.window import LauncherWindow


@pytest.fixture
def widgets(monkeypatch: pytest.MonkeyPatch) -> dict[str, Mock]:
    for name in ("Tk", "StringVar", "BooleanVar"):
        monkeypatch.setattr(f"desktop.window.tk.{name}", Mock())
    factories = {}
    for name in ("Frame", "Label", "Button", "Entry", "Checkbutton", "Separator"):
        factories[name] = Mock(side_effect=lambda *args, **kwargs: Mock())
        monkeypatch.setattr(f"desktop.window.ttk.{name}", factories[name])
    return factories


@pytest.fixture
def controller(tmp_path: Path) -> Mock:
    instance = Mock()
    instance.settings = Settings(data_dir=tmp_path / "data")
    instance.status = ServerStatus(ServerState.STOPPED, None, (), None, None)
    return instance


@pytest.fixture(params=["ShuttleScholar", "ShuttleScholar.app"])
def bundle(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    directory = tmp_path / "application" / str(request.param)
    directory.mkdir(parents=True)
    return directory


@pytest.mark.parametrize("state", [ServerState.STOPPED, ServerState.RUNNING])
def test_installed_launcher_shows_location_without_offering_installation_management(
    widgets: dict[str, Mock],
    controller: Mock,
    bundle: Path,
    monkeypatch: pytest.MonkeyPatch,
    state: ServerState,
) -> None:
    manifest = InstallationManifest(
        platform=sys.platform,
        target_directory=str(bundle.parent),
        data_directory=str(controller.settings.data_dir),
        bundle_name="ShuttleScholar.app" if bundle.name.endswith(".app") else "ShuttleScholar",
        inventory={},
    )
    (bundle.parent / MANIFEST_NAME).write_text(manifest.model_dump_json(), encoding="utf-8")
    launcher = LauncherWindow(controller, installed_directory=bundle)
    controller.status = ServerStatus(state, None, (), None, None)
    launcher._refresh()

    labels = [call.kwargs.get("text", "") for call in widgets["Label"].call_args_list]
    assert "Installed" in labels
    assert f"Location: {bundle.parent}" in labels
    assert any("separate extracted bundle" in label for label in labels)
    assert not any(
        call.kwargs.get("text") == "Manage installation"
        for call in widgets["Button"].call_args_list
    )
    cast(Mock, launcher._start_button).configure.assert_called_with(
        state="disabled" if state == ServerState.RUNNING else "normal"
    )
    cast(Mock, launcher._open_button).configure.assert_called_with(
        state="normal" if state == ServerState.RUNNING else "disabled"
    )

    installation_window = Mock()
    monkeypatch.setattr("desktop.installation_window.InstallationWindow", installation_window)
    launcher._manage_installation()
    installation_window.assert_not_called()
    assert not launcher._recovering


@pytest.mark.parametrize(
    ("state", "can_manage"),
    [
        (ServerState.STOPPED, True),
        (ServerState.FAILED, True),
        (ServerState.STARTING, False),
        (ServerState.RUNNING, False),
        (ServerState.STOPPING, False),
    ],
)
def test_extracted_launcher_can_manage_installation_only_when_server_is_inactive(
    widgets: dict[str, Mock],
    controller: Mock,
    bundle: Path,
    monkeypatch: pytest.MonkeyPatch,
    state: ServerState,
    can_manage: bool,
) -> None:
    launcher = LauncherWindow(controller, installed_directory=bundle)
    controller.status = ServerStatus(state, None, (), None, None)
    launcher._refresh()

    assert launcher._installation_button is not None
    cast(Mock, launcher._installation_button).configure.assert_called_with(
        state="normal" if can_manage else "disabled"
    )
    management_buttons = [
        call
        for call in widgets["Button"].call_args_list
        if call.kwargs.get("text") == "Manage installation"
    ]
    assert len(management_buttons) == 1
    installation_window = Mock()
    configure_logging = Mock()
    monkeypatch.setattr("desktop.installation_window.InstallationWindow", installation_window)
    monkeypatch.setattr("desktop.launcher.configure_logging", configure_logging)
    logging = Mock()
    logging.getLogger.return_value.handlers = []
    monkeypatch.setattr("desktop.window.logging", logging)

    management_buttons[0].kwargs["command"]()

    if can_manage:
        installation_window.assert_called_once_with(
            launcher._window, bundle, controller.settings.data_dir
        )
        installation_window.return_value.run.assert_called_once_with()
        configure_logging.assert_called_once_with(controller.settings.data_dir)
    else:
        installation_window.assert_not_called()
        configure_logging.assert_not_called()
    assert not launcher._recovering


def test_development_launcher_refreshes_without_installation_controls(
    widgets: dict[str, Mock], controller: Mock
) -> None:
    launcher = LauncherWindow(controller)
    controller.status = ServerStatus(ServerState.RUNNING, None, (), None, None)
    launcher._refresh()

    assert not any(
        call.kwargs.get("text") == "Manage installation"
        for call in widgets["Button"].call_args_list
    )
    cast(Mock, launcher._open_button).configure.assert_called_with(state="normal")
