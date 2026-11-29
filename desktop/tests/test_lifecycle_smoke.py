import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from desktop.lifecycle_smoke import InstalledApplication, main, run_lifecycle_command


def test_lifecycle_smoke_requires_result_from_windowed_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "desktop.lifecycle_smoke.subprocess.run",
        Mock(return_value=subprocess.CompletedProcess([], 0)),
    )
    with pytest.raises(AssertionError, match="did not report a result"):
        run_lifecycle_command(
            tmp_path / "app.exe", tmp_path / "run", tmp_path / "installed", tmp_path / "data"
        )


@pytest.mark.parametrize(
    ("success", "exit_code", "operation"),
    [(True, 1, "uninstall"), (False, 0, "uninstall"), (True, 0, "install")],
)
def test_lifecycle_smoke_rejects_mismatched_command_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    success: bool,
    exit_code: int,
    operation: str,
) -> None:
    def run_command(arguments: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        result_index = arguments.index("--result-file") + 1
        Path(arguments[result_index]).write_text(
            json.dumps({"success": success, "operation": operation}), encoding="utf-8"
        )
        assert arguments[1:3] == ["--uninstall", str(tmp_path / "installed")]
        assert arguments[arguments.index("--data-retention") + 1] == "delete"
        assert options["stdout"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(arguments, exit_code)

    monkeypatch.setattr("desktop.lifecycle_smoke.subprocess.run", run_command)
    with pytest.raises(AssertionError, match="failed|different operation"):
        run_lifecycle_command(
            tmp_path / "app.exe",
            tmp_path / "run",
            tmp_path / "installed",
            tmp_path / "data",
            data_retention="delete",
        )


def test_lifecycle_smoke_requires_reported_reason_for_expected_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run_command(arguments: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        result_index = arguments.index("--result-file") + 1
        Path(arguments[result_index]).write_text(
            json.dumps({"success": False, "operation": "install", "error": None}), encoding="utf-8"
        )
        assert "--upgrade" in arguments
        return subprocess.CompletedProcess(arguments, 1)

    monkeypatch.setattr("desktop.lifecycle_smoke.subprocess.run", run_command)
    with pytest.raises(AssertionError, match="nonempty string for error"):
        run_lifecycle_command(
            tmp_path / "app.exe",
            tmp_path / "run",
            tmp_path / "installed",
            tmp_path / "data",
            upgrade=True,
            expected_success=False,
        )


@pytest.mark.parametrize("allow_lan", [False, True])
def test_installed_launch_uses_saved_binding_without_development_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allow_lan: bool
) -> None:
    monkeypatch.setenv("PYTHONPATH", "unwanted-python-path")
    monkeypatch.setenv("SHUTTLE_DATA_DIR", "unwanted-data-path")
    monkeypatch.setenv("VIRTUAL_ENV", "unwanted-virtualenv")
    monkeypatch.setenv("PATH", "unwanted-developer-path")
    run_directory = tmp_path / "run"
    data_directory = tmp_path / "data"

    def start_process(arguments: list[str], **options: object) -> Mock:
        assert "--data-dir" not in arguments
        assert ("--allow-lan" in arguments) is allow_lan
        environment = options["env"]
        assert isinstance(environment, dict)
        assert "PYTHONPATH" not in environment
        assert "SHUTTLE_DATA_DIR" not in environment
        assert "VIRTUAL_ENV" not in environment
        assert "unwanted-developer-path" not in environment["PATH"]
        (run_directory / "status.json").write_text(
            json.dumps(
                {
                    "state": "running",
                    "bound_host": "0.0.0.0" if allow_lan else "127.0.0.1",
                    "phone_urls": [],
                    "data_dir": str(data_directory),
                    "local_url": "http://127.0.0.1:8765",
                }
            ),
            encoding="utf-8",
        )
        return Mock(poll=Mock(return_value=None))

    monkeypatch.setattr("desktop.lifecycle_smoke.subprocess.Popen", start_process)
    application = InstalledApplication(
        tmp_path / "app.exe", run_directory, data_directory, allow_lan
    )

    assert application.start() == "http://127.0.0.1:8765"


@pytest.mark.parametrize(
    ("host", "data_dir", "message"),
    [("0.0.0.0", "expected", "unexpected binding"), ("127.0.0.1", "wrong", "saved data directory")],
)
def test_installed_launch_rejects_wrong_network_or_data_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    host: str,
    data_dir: str,
    message: str,
) -> None:
    run_directory = tmp_path / "run"

    def start_process(arguments: list[str], **options: object) -> Mock:
        (run_directory / "status.json").write_text(
            json.dumps(
                {
                    "state": "running",
                    "bound_host": host,
                    "phone_urls": [],
                    "data_dir": str(tmp_path / data_dir),
                    "local_url": "http://127.0.0.1:8765",
                }
            ),
            encoding="utf-8",
        )
        return Mock(poll=Mock(return_value=None))

    monkeypatch.setattr("desktop.lifecycle_smoke.subprocess.Popen", start_process)
    application = InstalledApplication(tmp_path / "app.exe", run_directory, tmp_path / "expected")

    with pytest.raises(AssertionError, match=message):
        application.start()


def test_failed_lifecycle_retains_honest_platform_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "app.exe"
    executable.touch()
    evidence_file = tmp_path / "evidence.json"
    monkeypatch.setattr(
        "sys.argv", ["lifecycle_smoke", str(executable), "--evidence-file", str(evidence_file)]
    )
    monkeypatch.setattr(
        "desktop.lifecycle_smoke.LifecycleVerification.run",
        Mock(side_effect=AssertionError("Upgrade did not preserve data.")),
    )
    with pytest.raises(AssertionError, match="Upgrade did not preserve data"):
        main()

    evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
    assert evidence["success"] is False
    assert evidence["error"] == "Upgrade did not preserve data."
    assert evidence["checks"] == []
    assert evidence["platform"]
    assert evidence["architecture"]
    assert evidence["physical_phone_verified"] is False
    assert evidence["manual_gui_verified"] is False
    assert evidence["clean_machine_verified"] is False
    assert evidence["signed_release"] is False
