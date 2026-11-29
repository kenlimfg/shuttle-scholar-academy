import argparse
import hashlib
import json
import platform
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from desktop.smoke import (
    ApplicationClient,
    FrozenApplication,
    check_frontend,
    decode_object,
    required_string,
    run_recovery_command,
)


class InstalledApplication(FrozenApplication):
    def __init__(
        self,
        executable: Path,
        run_directory: Path,
        data_directory: Path,
        allow_lan: bool = False,
    ) -> None:
        super().__init__(executable, run_directory, data_directory)
        self._allow_lan = allow_lan

    def start(self) -> str:
        self._run_directory.mkdir(parents=True)
        creation_flags = 0
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NO_WINDOW
        # Omitting --data-dir verifies that the installed launcher remembers its binding.
        self._process = subprocess.Popen(
            [
                str(self._executable),
                "--headless",
                "--port",
                "0",
                "--data-mode",
                "sample",
                *(["--allow-lan"] if self._allow_lan else []),
                "--status-file",
                str(self._status_file),
                "--stop-file",
                str(self._stop_file),
            ],
            cwd=self._run_directory,
            env=self._isolated_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise AssertionError(
                    f"Installed launcher exited with code {self._process.returncode}."
                )
            if self._status_file.is_file():
                status = decode_object(self._status_file.read_bytes())
                if status.get("state") == "failed":
                    raise AssertionError(f"Installed launcher failed: {status.get('error')}.")
                if status.get("state") == "running":
                    expected_host = "0.0.0.0" if self._allow_lan else "127.0.0.1"
                    if status.get("bound_host") != expected_host:
                        raise AssertionError("The installed launcher used an unexpected binding.")
                    if not self._allow_lan and status.get("phone_urls") != []:
                        raise AssertionError(
                            "The installed launcher unexpectedly enabled LAN access."
                        )
                    if status.get("data_dir") != str(self._data_directory):
                        raise AssertionError(
                            "The installed launcher lost its saved data directory."
                        )
                    self._base_url = required_string(status, "local_url")
                    return self._base_url
            time.sleep(0.1)
        raise TimeoutError("The installed application did not become ready within 45 seconds.")


def run_lifecycle_command(
    executable: Path,
    run_directory: Path,
    target: Path,
    data_directory: Path,
    *,
    upgrade: bool = False,
    data_retention: str | None = None,
    expected_success: bool = True,
) -> dict[str, object]:
    run_directory.mkdir(parents=True)
    result_file = run_directory / "lifecycle-result.json"
    operation = "uninstall" if data_retention is not None else "install"
    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = subprocess.CREATE_NO_WINDOW
    completed = subprocess.run(
        [
            str(executable),
            f"--{operation}",
            str(target),
            *(["--upgrade"] if upgrade else []),
            *(["--data-retention", data_retention] if data_retention is not None else []),
            "--data-dir",
            str(data_directory),
            "--result-file",
            str(result_file),
        ],
        cwd=run_directory,
        env=FrozenApplication._isolated_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
        timeout=90,
        check=False,
    )
    if not result_file.is_file():
        raise AssertionError(f"Lifecycle command did not report a result ({completed.returncode}).")
    result = decode_object(result_file.read_bytes())
    if result.get("operation") != operation:
        raise AssertionError("Lifecycle command performed a different operation.")
    expected_exit = 0 if expected_success else 1
    if result.get("success") is not expected_success or completed.returncode != expected_exit:
        raise AssertionError(f"Lifecycle command failed: {result} (exit {completed.returncode}).")
    if not expected_success:
        required_string(result, "error")
    return result


class LifecycleVerification:
    def __init__(self, executable: Path, workspace: Path, checks: list[str]) -> None:
        self._executable = executable
        self._workspace = workspace
        self._checks = checks
        self._target = workspace / "installed"
        self._data = workspace / "business-data"
        self._account: dict[str, object] = {
            "business_name": "Lifecycle sample business",
            "display_name": "Lifecycle owner",
            "email": "lifecycle@example.com",
            "password": secrets.token_urlsafe(24),
        }
        self._saved_student: dict[str, object] = {}

    def _install(self, run_name: str, upgrade: bool = False) -> Path:
        result = run_lifecycle_command(
            self._executable,
            self._workspace / run_name,
            self._target,
            self._data,
            upgrade=upgrade,
        )
        installed = Path(required_string(result, "executable")).resolve()
        if not installed.is_relative_to(self._target) or not installed.is_file():
            raise AssertionError("Installation did not produce an executable inside its target.")
        return installed

    def _check_saved_data(self, client: ApplicationClient) -> None:
        if client.request_json("/api/v1/auth/status").get("setup_required") is not False:
            raise AssertionError("The installation lost the existing owner account.")
        client.request_json(
            "/api/v1/auth/login",
            "POST",
            {"email": self._account["email"], "password": self._account["password"]},
        )
        student_id = required_string(self._saved_student, "id")
        if client.request_json(f"/api/v1/students/{student_id}") != self._saved_student:
            raise AssertionError("The installation changed a saved business record.")

    def _relaunch(self, executable: Path, run_name: str, allow_lan: bool = False) -> None:
        application = InstalledApplication(
            executable, self._workspace / run_name, self._data, allow_lan
        )
        try:
            client = ApplicationClient(application.start())
            client.request_json("/api/v1/health")
            self._check_saved_data(client)
        finally:
            application.stop()

    def run(self) -> None:
        downloaded_digest = hashlib.sha256(self._executable.read_bytes()).digest()
        installed = self._install("install")
        self._checks.append("clean_install")
        unrelated = self._workspace / "unrelated.txt"
        unrelated.write_text("Preserve unrelated files.\n", encoding="utf-8")

        application = InstalledApplication(installed, self._workspace / "first-launch", self._data)
        try:
            client = ApplicationClient(application.start())
            check_frontend(client)
            if client.request_json("/api/v1/auth/status").get("setup_required") is not True:
                raise AssertionError("A clean installation must require first-owner setup.")
            client.request_json(
                "/api/v1/auth/bootstrap", "POST", self._account, expected_status=201
            )
            session = client.request_json("/api/v1/auth/session")
            self._saved_student = client.request_json(
                "/api/v1/students",
                "POST",
                {"name": "Fictional lifecycle student", "recurring_slot_ids": []},
                required_string(session, "csrf_token"),
                expected_status=201,
            )
            self._checks.append("first_launch_setup_and_saved_record")
            run_lifecycle_command(
                self._executable,
                self._workspace / "upgrade-while-running",
                self._target,
                self._data,
                upgrade=True,
                expected_success=False,
            )
            run_lifecycle_command(
                self._executable,
                self._workspace / "uninstall-while-running",
                self._target,
                self._data,
                data_retention="delete",
                expected_success=False,
            )
            client.request_json("/api/v1/health")
            student_id = required_string(self._saved_student, "id")
            if client.request_json(f"/api/v1/students/{student_id}") != self._saved_student:
                raise AssertionError(
                    "Refused lifecycle operations changed the running application."
                )
            self._checks.append("running_upgrade_and_uninstall_refused")
        finally:
            application.stop()
        self._checks.append("graceful_shutdown_and_closed_listener")

        self._relaunch(installed, "relaunch-lan", allow_lan=True)
        self._checks.extend(
            ["relaunch_preserves_binding_and_records", "opt_in_lan_binding_local_http"]
        )
        archive = self._workspace / "exported-business.ssbackup"
        run_recovery_command(installed, self._workspace / "export", self._data, archive)
        archive_digest = hashlib.sha256(archive.read_bytes()).digest()
        installed = self._install("upgrade", upgrade=True)
        self._relaunch(installed, "upgraded-launch")
        self._checks.append("bundle_upgrade_preserves_account_and_records")

        database = self._data / "shuttle-scholar-sample.sqlite3"
        unknown_target_file = self._target / "unrelated.txt"
        unknown_target_file.write_text("Preserve unknown target files.\n", encoding="utf-8")
        run_lifecycle_command(
            self._executable,
            self._workspace / "uninstall-unknown-target",
            self._target,
            self._data,
            data_retention="keep",
            expected_success=False,
        )
        if not installed.is_file() or not database.is_file():
            raise AssertionError("Refused uninstall changed the software or business data.")
        if unknown_target_file.read_text(encoding="utf-8") != "Preserve unknown target files.\n":
            raise AssertionError("Refused uninstall changed an unrecognized target file.")
        unknown_target_file.unlink()
        self._checks.append("unrecognized_target_files_refuse_uninstall")

        run_lifecycle_command(
            self._executable,
            self._workspace / "uninstall-keep",
            self._target,
            self._data,
            data_retention="keep",
        )
        if self._target.exists() or not database.is_file():
            raise AssertionError(
                "Keep-data uninstall must remove software and retain business data."
            )
        self._checks.append("uninstall_keeps_business_data")
        installed = self._install("reinstall")
        self._relaunch(installed, "reinstalled-launch")
        self._checks.append("reinstall_reuses_saved_account_and_records")

        unknown_data_file = self._data / "unrelated.txt"
        unknown_data_file.write_text("Preserve unknown data files.\n", encoding="utf-8")
        run_lifecycle_command(
            self._executable,
            self._workspace / "uninstall-unknown-data",
            self._target,
            self._data,
            data_retention="delete",
            expected_success=False,
        )
        if not installed.is_file() or not database.is_file():
            raise AssertionError("Refused deletion changed the software or business data.")
        if unknown_data_file.read_text(encoding="utf-8") != "Preserve unknown data files.\n":
            raise AssertionError("Refused deletion changed an unrecognized data file.")
        unknown_data_file.unlink()
        self._checks.append("unrecognized_data_files_refuse_deletion")

        run_lifecycle_command(
            self._executable,
            self._workspace / "uninstall-delete",
            self._target,
            self._data,
            data_retention="delete",
        )
        if self._target.exists() or any(self._data.glob("shuttle-scholar-*.sqlite3*")):
            raise AssertionError("Delete-data uninstall left installed software or business data.")
        if unrelated.read_text(encoding="utf-8") != "Preserve unrelated files.\n":
            raise AssertionError("Uninstall changed an unrelated file.")
        if hashlib.sha256(archive.read_bytes()).digest() != archive_digest:
            raise AssertionError("Uninstall changed the separately exported backup.")
        if hashlib.sha256(self._executable.read_bytes()).digest() != downloaded_digest:
            raise AssertionError("Uninstall changed the separate downloaded executable.")
        self._checks.extend(
            ["explicit_data_deletion", "external_backup_and_unrelated_files_retained"]
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify the frozen desktop installation lifecycle."
    )
    parser.add_argument("executable", type=Path, help="Executable path or macOS .app directory.")
    parser.add_argument("--evidence-file", type=Path, help="Write platform coverage as JSON.")
    options = parser.parse_args()
    executable = options.executable.resolve()
    if executable.suffix == ".app":
        executable = executable / "Contents" / "MacOS" / "ShuttleScholar"
    if not executable.is_file():
        parser.error("The packaged executable does not exist. Build it first.")
    checks: list[str] = []
    evidence: dict[str, object] = {
        "schema_version": 1,
        "platform": sys.platform,
        "architecture": platform.machine(),
        "signed_release": False,
        "signing_limitation": "No release signing or Apple notarization is configured.",
        "physical_phone_verified": False,
        "manual_gui_verified": False,
        "clean_machine_verified": False,
        "environment": "System PATH only; Python, virtualenv, and application overrides removed.",
        "upgrade_scope": "Current bundle replacement; schema upgrade tests run separately.",
        "checks": checks,
        "success": False,
    }
    try:
        with tempfile.TemporaryDirectory(prefix="shuttle-lifecycle-smoke-") as temporary_directory:
            workspace = Path(temporary_directory).resolve()
            try:
                LifecycleVerification(executable, workspace, checks).run()
            except Exception:
                log_file = workspace / "business-data" / "desktop.log"
                if log_file.is_file():
                    print(log_file.read_text(encoding="utf-8")[-8000:], file=sys.stderr)
                raise
        evidence["success"] = True
    except Exception as error:
        evidence["error"] = str(error)
        raise
    finally:
        if options.evidence_file is not None:
            options.evidence_file.parent.mkdir(parents=True, exist_ok=True)
            options.evidence_file.write_text(
                json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
            )
    print(
        "Frozen install, launch, LAN binding, shutdown, upgrade, "
        "and both uninstall choices verified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
