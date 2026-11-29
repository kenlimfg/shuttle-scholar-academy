import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

from desktop.smoke import FrozenApplication, run_recovery_command


@dataclass
class FakeProcess:
    return_code: int | None
    wait_return_code: int = 0
    waits: list[float] = field(default_factory=list)

    def poll(self) -> int | None:
        return self.return_code

    def wait(self, timeout: float) -> int:
        self.waits.append(timeout)
        self.return_code = self.wait_return_code
        return self.wait_return_code


@pytest.fixture
def application(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FrozenApplication:
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    application = FrozenApplication(tmp_path / "unused.exe", run_directory, tmp_path / "data")
    monkeypatch.setattr(application, "_base_url", "http://127.0.0.1:8765")
    closed_connection = MagicMock()
    closed_connection.__enter__.return_value.connect_ex.return_value = 1
    monkeypatch.setattr("desktop.smoke.socket.socket", Mock(return_value=closed_connection))
    return application


@pytest.mark.parametrize("exit_code", [1, -9])
def test_stop_rejects_a_process_that_already_crashed(
    application: FrozenApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    exit_code: int,
) -> None:
    process = FakeProcess(return_code=exit_code)
    monkeypatch.setattr(application, "_process", process)

    with pytest.raises(AssertionError, match=f"stopped with code {exit_code}"):
        application.stop()

    assert process.waits == []
    assert not (tmp_path / "run" / "stop").exists()


def test_stop_rejects_an_unsolicited_successful_exit_after_readiness(
    application: FrozenApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(application, "_process", FakeProcess(return_code=0))

    with pytest.raises(AssertionError, match="exited before shutdown was requested"):
        application.stop()


def test_stop_rejects_failure_during_requested_shutdown(
    application: FrozenApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    process = FakeProcess(return_code=None, wait_return_code=2)
    monkeypatch.setattr(application, "_process", process)

    with pytest.raises(AssertionError, match="stopped with code 2"):
        application.stop()

    assert process.waits == [15]
    assert (tmp_path / "run" / "stop").is_file()


def test_successful_requested_shutdown_can_be_checked_again(
    application: FrozenApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    process = FakeProcess(return_code=None)
    monkeypatch.setattr(application, "_process", process)

    application.stop()
    application.stop()

    assert process.waits == [15]
    assert (tmp_path / "run" / "stop").is_file()


def test_recovery_smoke_requires_json_result_from_windowed_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "desktop.smoke.subprocess.run", Mock(return_value=subprocess.CompletedProcess([], 0))
    )
    with pytest.raises(AssertionError, match="did not report a result"):
        run_recovery_command(
            tmp_path / "app.exe", tmp_path / "run", tmp_path / "data", tmp_path / "saved.ssbackup"
        )


def test_recovery_smoke_confirms_restore_and_checks_result_and_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run_command(arguments: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        result_index = arguments.index("--result-file") + 1
        Path(arguments[result_index]).write_text(
            json.dumps({"success": True, "operation": "restore"})
        )
        assert "--confirm-restore" in arguments
        assert options["stdout"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(arguments, 1)

    monkeypatch.setattr("desktop.smoke.subprocess.run", run_command)
    with pytest.raises(AssertionError, match="exit 1"):
        run_recovery_command(
            tmp_path / "app.exe",
            tmp_path / "run",
            tmp_path / "data",
            tmp_path / "saved.ssbackup",
            restore=True,
        )
