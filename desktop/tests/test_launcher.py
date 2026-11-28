import json
from pathlib import Path

import pytest
from shuttle_scholar.config import Settings

from desktop.launcher import run_headless, write_status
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
