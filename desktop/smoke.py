import argparse
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


def decode_object(content: bytes) -> dict[str, object]:
    payload: object = json.loads(content)
    if not isinstance(payload, dict) or not all(isinstance(key, str) for key in payload):
        raise AssertionError("Expected a JSON object.")
    return dict(payload)


def required_string(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise AssertionError(f"Expected a nonempty string for {key}.")
    return value


class ApplicationClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self._opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def fetch(
        self,
        path: str,
        method: str = "GET",
        payload: dict[str, object] | None = None,
        csrf_token: str | None = None,
    ) -> tuple[int, str, bytes]:
        address = urljoin(self.base_url, path)
        if urlparse(address).netloc != urlparse(self.base_url).netloc:
            raise AssertionError("The package must serve its assets locally.")
        headers = {"Origin": self.base_url}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if csrf_token is not None:
            headers["X-CSRF-Token"] = csrf_token
        request = Request(
            address,
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            headers=headers,
            method=method,
        )
        try:
            with self._opener.open(request, timeout=10) as response:
                return response.status, response.headers.get("Content-Type", ""), response.read()
        except HTTPError as error:
            with error:
                return error.code, error.headers.get("Content-Type", ""), error.read()

    def request_json(
        self,
        path: str,
        method: str = "GET",
        payload: dict[str, object] | None = None,
        csrf_token: str | None = None,
        expected_status: int = 200,
    ) -> dict[str, object]:
        status, content_type, content = self.fetch(path, method, payload, csrf_token)
        if status != expected_status:
            raise AssertionError(f"{method} {path}: expected {expected_status}, received {status}.")
        if status == 204:
            return {}
        if "application/json" not in content_type:
            raise AssertionError(f"{path} did not return JSON.")
        return decode_object(content)


class ScriptSources(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            source = dict(attrs).get("src")
            if source:
                self.sources.append(source)


class FrozenApplication:
    def __init__(self, executable: Path, run_directory: Path, data_directory: Path) -> None:
        self._executable = executable
        self._run_directory = run_directory
        self._data_directory = data_directory
        self._status_file = run_directory / "status.json"
        self._stop_file = run_directory / "stop"
        self._process: subprocess.Popen[bytes] | None = None
        self._base_url: str | None = None
        self._stop_requested = False

    def start(self) -> str:
        self._run_directory.mkdir(parents=True)
        creation_flags = 0
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NO_WINDOW
        self._process = subprocess.Popen(
            [
                str(self._executable),
                "--headless",
                "--port",
                "0",
                "--data-mode",
                "sample",
                "--data-dir",
                str(self._data_directory),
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
                    f"Packaged launcher exited with code {self._process.returncode}."
                )
            if self._status_file.is_file():
                status = decode_object(self._status_file.read_bytes())
                if status.get("state") == "failed":
                    raise AssertionError(f"Packaged launcher failed: {status.get('error')}.")
                if status.get("state") == "running":
                    if status.get("bound_host") != "127.0.0.1" or status.get("phone_urls") != []:
                        raise AssertionError("The launcher unexpectedly enabled LAN access.")
                    if status.get("data_dir") != str(self._data_directory):
                        raise AssertionError(
                            "The launcher did not use the external data directory."
                        )
                    self._base_url = required_string(status, "local_url")
                    return self._base_url
            time.sleep(0.1)
        raise TimeoutError("The packaged application did not become ready within 45 seconds.")

    def stop(self) -> None:
        if self._process is None:
            return
        return_code = self._process.poll()
        if return_code is None:
            self._stop_file.touch()
            self._stop_requested = True
            try:
                return_code = self._process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)
                raise AssertionError("The packaged application did not stop gracefully.") from None
        elif self._base_url is not None and not self._stop_requested and return_code == 0:
            raise AssertionError("The packaged application exited before shutdown was requested.")
        if return_code != 0:
            raise AssertionError(f"The packaged application stopped with code {return_code}.")
        if self._base_url is not None:
            port = urlparse(self._base_url).port
            if port is None:
                raise AssertionError("The launcher did not report its port.")
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
                connection.settimeout(1)
                if connection.connect_ex(("127.0.0.1", port)) == 0:
                    raise AssertionError("The server port remains open after the launcher stopped.")

    @staticmethod
    def _isolated_environment() -> dict[str, str]:
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith(("PYTHON", "SHUTTLE_"))
            and key.upper() not in {"VIRTUAL_ENV", "TCL_LIBRARY", "TK_LIBRARY"}
        }
        if sys.platform == "win32":
            system_directory = Path(os.environ.get("SystemRoot", "C:/Windows"))
            environment["PATH"] = os.pathsep.join(
                [str(system_directory / "System32"), str(system_directory)]
            )
        else:
            environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        # Exercise bundled timezone data even when the host provides its own database.
        environment["PYTHONTZPATH"] = ""
        return environment


def run_recovery_command(
    executable: Path,
    run_directory: Path,
    data_directory: Path,
    archive: Path,
    restore: bool = False,
    expected_success: bool = True,
) -> dict[str, object]:
    run_directory.mkdir(parents=True)
    result_file = run_directory / "recovery-result.json"
    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = subprocess.CREATE_NO_WINDOW
    completed = subprocess.run(
        [
            str(executable),
            "--restore" if restore else "--backup",
            str(archive),
            *(["--confirm-restore"] if restore else []),
            "--data-mode",
            "sample",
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
        timeout=45,
        check=False,
    )
    if not result_file.is_file():
        raise AssertionError(f"Packaged recovery did not report a result ({completed.returncode}).")
    result = decode_object(result_file.read_bytes())
    if result.get("success") is not expected_success or completed.returncode != (
        0 if expected_success else 1
    ):
        raise AssertionError(f"Packaged recovery failed: {result} (exit {completed.returncode}).")
    if result.get("operation") != ("restore" if restore else "backup"):
        raise AssertionError("Packaged recovery performed a different operation.")
    return result


def check_frontend(client: ApplicationClient) -> None:
    status, content_type, content = client.fetch("/")
    if status != 200 or "text/html" not in content_type:
        raise AssertionError("The packaged frontend was not served.")
    parser = ScriptSources()
    parser.feed(content.decode("utf-8"))
    if not parser.sources:
        raise AssertionError("The packaged page contains no compiled JavaScript.")
    for source in parser.sources:
        script_status, script_type, script = client.fetch(source)
        if script_status != 200 or "javascript" not in script_type or not script:
            raise AssertionError(f"The compiled asset {source} was not served as JavaScript.")
    if client.fetch("/missing-package-asset.js")[0] != 404:
        raise AssertionError("A missing asset must return 404.")
    client.request_json("/api/v1/missing", expected_status=404)


def check_lesson(
    client: ApplicationClient, expected_title: str, expected_lesson_count: int = 1
) -> None:
    listing = client.request_json("/api/v1/lessons")
    lessons = listing.get("lessons")
    if not isinstance(lessons, list) or len(lessons) != expected_lesson_count:
        raise AssertionError("The saved schedule has an unexpected number of lessons.")
    samples = [
        item for item in lessons if isinstance(item, dict) and item.get("id") == "sample-lesson-001"
    ]
    if len(samples) != 1 or samples[0].get("title") != expected_title:
        raise AssertionError("The persisted sample lesson did not match the expected record.")


def check_monthly_draft(client: ApplicationClient, csrf_token: str) -> dict[str, object]:
    class_type = client.request_json(
        "/api/v1/class-types",
        "POST",
        {
            "name": "Packaged group",
            "fee_unit": "lesson",
            "fee_scope": "student",
            "fee_amount_minor": 6500,
        },
        csrf_token,
        expected_status=201,
    )
    slot = client.request_json(
        "/api/v1/recurring-slots",
        "POST",
        {
            "name": "Packaged Monday class",
            "class_type_id": required_string(class_type, "id"),
            "weekday": 1,
            "start_time": "19:00",
            "duration_minutes": 60,
        },
        csrf_token,
        expected_status=201,
    )
    client.request_json(
        "/api/v1/students",
        "POST",
        {
            "name": "Packaged sample student",
            "recurring_slot_ids": [required_string(slot, "id")],
        },
        csrf_token,
        expected_status=201,
    )
    plan = client.request_json(
        "/api/v1/monthly-plans/2026-12/generate", "POST", {"version": None}, csrf_token
    )
    lessons = plan.get("lessons")
    if not isinstance(lessons, list) or len(lessons) != 4:
        raise AssertionError("The packaged draft must contain four December Mondays.")
    first = lessons[0]
    if (
        not isinstance(first, dict)
        or first.get("starts_at") != "2026-12-07T11:00:00Z"
        or first.get("participant_count") != 1
        or first.get("venue_name") is not None
        or first.get("fee_amount_minor") != 6500
    ):
        raise AssertionError("Packaged planning lost its timezone, enrolment, or fee snapshot.")
    return plan


def check_lesson_resources(
    client: ApplicationClient, csrf_token: str, plan: dict[str, object]
) -> tuple[str, dict[str, object]]:
    lessons = plan.get("lessons")
    if not isinstance(lessons, list) or not lessons or not isinstance(lessons[0], dict):
        raise AssertionError("Expected a prepared lesson for the packaged resource check.")
    lesson_id = required_string(lessons[0], "id")
    venue = client.request_json(
        "/api/v1/venues",
        "POST",
        {"name": "Packaged resource hall"},
        csrf_token,
        expected_status=201,
    )
    court = client.request_json(
        "/api/v1/courts",
        "POST",
        {
            "name": "Packaged booked court",
            "venue_id": required_string(venue, "id"),
            "court_type": "Standard",
            "hourly_rate_minor": 4000,
        },
        csrf_token,
        expected_status=201,
    )
    coach = client.request_json(
        "/api/v1/coaches",
        "POST",
        {"name": "Packaged proposed coach", "rate_amount_minor": None, "rate_unit": "lesson"},
        csrf_token,
        expected_status=201,
    )
    path = f"/api/v1/lessons/{lesson_id}/resources"
    original = client.request_json(path)
    saved = client.request_json(
        path,
        "PUT",
        {
            "version": original.get("version"),
            "players_per_court_override": 6,
            "players_per_coach_override": 6,
            "assignments": [
                {
                    "kind": "court",
                    "resource_id": required_string(court, "id"),
                    "status": "confirmed",
                    "rate_override": None,
                },
                {
                    "kind": "coach",
                    "resource_id": required_string(coach, "id"),
                    "status": "proposed",
                    "rate_override": {"amount_minor": 0, "unit": "lesson"},
                },
            ],
        },
        csrf_token,
    )
    assignments = saved.get("assignments")
    if not isinstance(assignments, list) or len(assignments) != 2:
        raise AssertionError("The package did not save both resource assignments.")
    statuses = {
        assignment.get("kind"): assignment.get("status")
        for assignment in assignments
        if isinstance(assignment, dict)
    }
    if statuses != {"court": "confirmed", "coach": "proposed"}:
        raise AssertionError("The package lost the manual resource confirmation states.")
    costs = saved.get("costs")
    if not isinstance(costs, dict) or costs.get("total") != {
        "known_amount_minor": 4000,
        "unknown_count": 0,
        "total_amount_minor": 4000,
    }:
        raise AssertionError(
            "Packaged resource costs lost the known rate or explicit zero override."
        )
    return path, saved


def check_attendance(
    client: ApplicationClient, csrf_token: str, plan: dict[str, object]
) -> dict[str, dict[str, object]]:
    lessons = plan.get("lessons")
    if (
        not isinstance(lessons, list)
        or len(lessons) < 2
        or not isinstance(lessons[0], dict)
        or not isinstance(lessons[1], dict)
    ):
        raise AssertionError("Attendance smoke needs two planned lessons.")
    source_id = required_string(lessons[0], "id")
    target_id = required_string(lessons[1], "id")
    participants = lessons[0].get("participants")
    if (
        not isinstance(participants, list)
        or not participants
        or not isinstance(participants[0], dict)
    ):
        raise AssertionError("Attendance smoke needs a planned participant.")
    participant_id = required_string(participants[0], "id")
    student_id = required_string(participants[0], "student_id")
    plan_path = "/api/v1/monthly-plans/2026-12"
    excluded = client.request_json(
        f"{plan_path}/selections",
        "PUT",
        {
            "version": plan.get("version"),
            "selections": [{"lesson_id": target_id, "student_id": student_id, "included": False}],
        },
        csrf_token,
    )
    published = client.request_json(
        f"{plan_path}/confirm", "POST", {"version": excluded.get("version")}, csrf_token
    )
    held = client.request_json(
        "/api/v1/billing/2026-12/generate", "POST", {"include_court_costs": False}, csrf_token
    )
    bookings = held.get("bookings")
    if (
        held.get("bills") != []
        or not isinstance(bookings, list)
        or len(bookings) != 3
        or not all(
            isinstance(booking, dict)
            and booking.get("awaiting_reply") is True
            and booking.get("charge_id") is None
            for booking in bookings
        )
    ):
        raise AssertionError("The package must hold all three bookings until the student replies.")
    client.request_json(
        f"{plan_path}/replies",
        "PUT",
        {
            "version": published.get("version"),
            "recurring_slot_id": required_string(lessons[0], "recurring_slot_id"),
            "student_id": student_id,
            "confirmed": True,
        },
        csrf_token,
    )
    source_path = f"/api/v1/lessons/{source_id}/attendance"
    target_path = f"/api/v1/lessons/{target_id}/attendance"
    source = client.request_json(source_path)
    attendance_input = {
        "version": source.get("version"),
        "attendance_status": "absent",
        "attendance_note": "Fictional missed lesson for package verification",
    }
    client.request_json(
        f"/api/v1/participants/{participant_id}/attendance",
        "PUT",
        attendance_input,
        expected_status=403,
    )
    source = client.request_json(
        f"/api/v1/participants/{participant_id}/attendance", "PUT", attendance_input, csrf_token
    )
    target = client.request_json(target_path)
    move_input = {
        "version": source.get("version"),
        "target_lesson_id": target_id,
        "target_version": target.get("version"),
    }
    client.request_json(
        f"/api/v1/participants/{participant_id}/move", "POST", move_input, csrf_token
    )
    client.request_json(
        f"/api/v1/participants/{participant_id}/move",
        "POST",
        move_input,
        csrf_token,
        expected_status=409,
    )
    source = client.request_json(source_path)
    target = client.request_json(target_path)
    source_rows = source.get("participants")
    target_rows = target.get("participants")
    if (
        not isinstance(source_rows, list)
        or len(source_rows) != 1
        or not isinstance(source_rows[0], dict)
        or not isinstance(target_rows, list)
        or len(target_rows) != 1
        or not isinstance(target_rows[0], dict)
    ):
        raise AssertionError("Moving must retain the source and one replacement booking.")
    original, replacement = source_rows[0], target_rows[0]
    if (
        original.get("booking_status") != "moved"
        or original.get("attendance_status") != "absent"
        or original.get("effective_included") is not False
        or replacement.get("root_participant_id") != participant_id
        or replacement.get("previous_participant_id") != participant_id
        or replacement.get("effective_included") is not True
        or replacement.get("included") is not False
        or replacement.get("attendance_status") != "unmarked"
    ):
        raise AssertionError("Packaged moves lost their source, attendance, or planning exclusion.")
    trial_student = client.request_json(
        "/api/v1/students",
        "POST",
        {"name": "Packaged free trial student"},
        csrf_token,
        expected_status=201,
    )
    target = client.request_json(
        f"/api/v1/lessons/{target_id}/participants",
        "POST",
        {
            "version": target.get("version"),
            "student_id": required_string(trial_student, "id"),
            "kind": "trial",
            "fee_amount_minor": 0,
        },
        csrf_token,
        expected_status=201,
    )
    target_rows = target.get("participants")
    if not isinstance(target_rows, list) or not any(
        isinstance(row, dict)
        and row.get("student_id") == trial_student.get("id")
        and row.get("kind") == "trial"
        and row.get("fee_amount_minor") == 0
        and row.get("attendance_status") == "unmarked"
        for row in target_rows
    ):
        raise AssertionError("The packaged trial lost its explicit zero fee.")
    return {source_path: source, target_path: target}


def check_billing(client: ApplicationClient, csrf_token: str) -> dict[str, object]:
    path = "/api/v1/billing/2026-12/generate"
    client.request_json(path, "POST", {"include_court_costs": False}, expected_status=403)
    generated = client.request_json(path, "POST", {"include_court_costs": False}, csrf_token)
    repeated = client.request_json(path, "POST", {"include_court_costs": False}, csrf_token)
    if repeated != generated:
        raise AssertionError("Repeated generation changed the packaged charges.")
    bills = generated.get("bills")
    if not isinstance(bills, list) or len(bills) != 2:
        raise AssertionError("Expected separate regular and free-trial bills.")
    regular = next(
        (bill for bill in bills if isinstance(bill, dict) and bill.get("total_minor") == 19500),
        None,
    )
    if regular is None:
        raise AssertionError("The moved booking was not charged once at its original price.")
    charges = regular.get("charges")
    if not isinstance(charges, list) or len(charges) != 3:
        raise AssertionError("The excluded date or moved replacement created another charge.")
    bill_id = required_string(regular, "id")
    partial_input = {
        "request_key": "package-partial-receipt",
        "version": regular.get("version"),
        "amount_minor": 5000,
        "note": "Fictional package check receipt",
    }
    partial_path = f"/api/v1/bills/{bill_id}/receipts"
    partial = client.request_json(partial_path, "POST", partial_input, csrf_token)
    if (
        partial.get("received_minor") != 5000
        or partial.get("balance_minor") != 14500
        or client.request_json(partial_path, "POST", partial_input, csrf_token) != partial
    ):
        raise AssertionError("A partial receipt or its retry changed the packaged balance.")
    settlement_input = {
        "request_key": "package-paid-checkbox",
        "version": partial.get("version"),
    }
    settlement_path = f"/api/v1/bills/{bill_id}/settle"
    settled = client.request_json(settlement_path, "POST", settlement_input, csrf_token)
    receipts = settled.get("receipts")
    if (
        settled.get("received_minor") != 19500
        or settled.get("balance_minor") != 0
        or not isinstance(receipts, list)
        or len(receipts) != 2
        or client.request_json(settlement_path, "POST", settlement_input, csrf_token) != settled
    ):
        raise AssertionError("Settlement or retry did not preserve exactly two receipts.")
    return client.request_json("/api/v1/billing?month=2026-12")


def check_reconciliation_and_figures(
    client: ApplicationClient, csrf_token: str, billing: dict[str, object]
) -> tuple[dict[str, object], dict[str, object], str]:
    bills = billing.get("bills")
    if not isinstance(bills, list):
        raise AssertionError("Reconciliation smoke needs saved bills.")
    for bill in bills:
        if not isinstance(bill, dict) or not isinstance(bill.get("charges"), list):
            continue
        for charge in bill["charges"]:
            if not isinstance(charge, dict) or charge.get("received_minor", 0) <= 0:
                continue
            participant_id = required_string(charge, "participant_id")
            roster_path = f"/api/v1/lessons/{required_string(charge, 'lesson_id')}/attendance"
            roster = client.request_json(roster_path)
            participants = roster.get("participants")
            if not isinstance(participants, list):
                continue
            if not any(
                isinstance(row, dict)
                and row.get("id") == participant_id
                and row.get("effective_included") is True
                for row in participants
            ):
                continue
            roster = client.request_json(
                f"/api/v1/participants/{participant_id}/attendance",
                "PUT",
                {
                    "version": roster.get("version"),
                    "attendance_status": "absent",
                    "attendance_note": "Fictional package approval",
                },
                csrf_token,
            )
            entitlement = client.request_json(
                f"/api/v1/participants/{participant_id}/reconciliation",
                "POST",
                {
                    "version": roster.get("version"),
                    "bill_version": bill.get("version"),
                    "note": "Fictional package check",
                },
                csrf_token,
            )
            if entitlement.get("status") != "available":
                raise AssertionError("A paid approved absence did not retain a credit.")
            entitlement_id = required_string(entitlement, "id")
            reversed_entitlement = client.request_json(
                f"/api/v1/reconciliation/{entitlement_id}/reverse",
                "POST",
                {"version": entitlement.get("version"), "note": "Correct the sample approval"},
                csrf_token,
            )
            if reversed_entitlement.get("status") != "reversed":
                raise AssertionError("The approval reversal was not retained.")
            expense_input = {
                "month": "2026-12",
                "description": "Fictional shuttlecocks",
                "amount_minor": 1000,
                "request_key": "package-expense",
            }
            expense = client.request_json(
                "/api/v1/expenses", "POST", expense_input, csrf_token, expected_status=201
            )
            retry = client.request_json(
                "/api/v1/expenses", "POST", expense_input, csrf_token, expected_status=201
            )
            if retry != expense:
                raise AssertionError("Retrying created a different expense.")
            report = client.request_json("/api/v1/reports?month=2026-12")
            if report.get("expenses") != [expense]:
                raise AssertionError("The report did not retain exactly one expense.")
            return client.request_json("/api/v1/reconciliation?month=2026-12"), report, roster_path
    raise AssertionError("Reconciliation smoke needs an included paid original booking.")


def check_calendar(client: ApplicationClient, sample_title: str, report: dict[str, object]) -> None:
    calendar = client.request_json("/api/v1/calendar?month=2026-12")
    lessons = calendar.get("lessons")
    if not isinstance(lessons, list) or len(lessons) != 5 or calendar.get("lesson_count") != 5:
        raise AssertionError("The calendar did not retain the confirmed month and sample lesson.")
    planned_figures: list[object] = []
    for lesson in lessons:
        if not isinstance(lesson, dict):
            raise AssertionError("Invalid calendar lesson.")
        if lesson.get("id") == "sample-lesson-001":
            if lesson.get("title") != sample_title or lesson.get("figures") is not None:
                raise AssertionError("The sample calendar lesson changed or fabricated figures.")
        else:
            figures = lesson.get("figures")
            if not isinstance(figures, list) or lesson.get("workflow_month") != "2026-12":
                raise AssertionError("A confirmed lesson lost its figures or workflow month.")
            planned_figures.extend(figures)
    if planned_figures != report.get("lessons"):
        raise AssertionError("Calendar lesson figures differ from the financial report.")


def verify_package(executable: Path, workspace: Path) -> None:
    data_directory = workspace / "business-data"
    password = secrets.token_urlsafe(24)
    account: dict[str, object] = {
        "business_name": "Desktop smoke business",
        "display_name": "Smoke owner",
        "email": "desktop-smoke@example.com",
        "password": password,
    }
    application = FrozenApplication(executable, workspace / "first-launch", data_directory)
    try:
        client = ApplicationClient(application.start())
        client.request_json("/api/v1/health")
        check_frontend(client)
        client.request_json("/api/v1/lessons", expected_status=401)
        if client.request_json("/api/v1/auth/status").get("setup_required") is not True:
            raise AssertionError("A new data directory must require local setup.")
        client.request_json("/api/v1/auth/bootstrap", "POST", account, expected_status=201)
        session = client.request_json("/api/v1/auth/session")
        csrf_token = required_string(session, "csrf_token")
        check_lesson(client, "Adult group")
        draft = check_monthly_draft(client, csrf_token)
        resource_path, _ = check_lesson_resources(client, csrf_token, draft)
        draft = client.request_json("/api/v1/monthly-plans/2026-12")
        check_lesson(client, "Adult group")
        rosters = check_attendance(client, csrf_token, draft)
        billing = check_billing(client, csrf_token)
        for path, roster in rosters.items():
            if client.request_json(path) != roster:
                raise AssertionError("Recording a receipt changed attendance or move history.")
        reconciliation, report, changed_roster_path = check_reconciliation_and_figures(
            client, csrf_token, billing
        )
        rosters[changed_roster_path] = client.request_json(changed_roster_path)
        billing = client.request_json("/api/v1/billing?month=2026-12")
        saved_plan = client.request_json("/api/v1/monthly-plans/2026-12")
        resources = client.request_json(resource_path)
        check_lesson(client, "Adult group", expected_lesson_count=5)
        check_calendar(client, "Adult group", report)
        client.request_json("/api/v1/auth/logout", "POST", expected_status=403)
        client.request_json(
            "/api/v1/auth/logout", "POST", csrf_token=csrf_token, expected_status=204
        )
        client.request_json("/api/v1/lessons", expected_status=401)
        client.request_json(next(iter(rosters)), expected_status=401)
        client.request_json("/api/v1/billing?month=2026-12", expected_status=401)
        client.request_json("/api/v1/reconciliation?month=2026-12", expected_status=401)
        client.request_json("/api/v1/reports?month=2026-12", expected_status=401)
        client.request_json("/api/v1/calendar?month=2026-12", expected_status=401)
        client.request_json(
            "/api/v1/auth/login", "POST", {"email": account["email"], "password": password}
        )
        archived_client = client
        archived_session = client.request_json("/api/v1/auth/session")
        locked_archive = workspace / "must-not-exist.ssbackup"
        run_recovery_command(
            executable,
            workspace / "backup-while-running",
            data_directory,
            locked_archive,
            expected_success=False,
        )
        if locked_archive.exists():
            raise AssertionError("A running application allowed an offline backup.")
    finally:
        application.stop()

    archive = workspace / "saved-business.ssbackup"
    run_recovery_command(executable, workspace / "backup", data_directory, archive)
    archive_digest = hashlib.sha256(archive.read_bytes()).digest()
    database_path = data_directory / "shuttle-scholar-sample.sqlite3"
    with closing(sqlite3.connect(database_path)) as database:
        cursor = database.execute(
            "UPDATE lessons SET title = ? WHERE id = ?",
            ("Persisted desktop lesson", "sample-lesson-001"),
        )
        if cursor.rowcount != 1:
            raise AssertionError("The packaged application did not persist its sample lesson.")
        database.commit()

    restarted = FrozenApplication(executable, workspace / "second-launch", data_directory)
    try:
        client = ApplicationClient(restarted.start())
        if client.request_json("/api/v1/auth/status").get("setup_required") is not False:
            raise AssertionError("Restarting lost the existing account.")
        client.request_json("/api/v1/auth/bootstrap", "POST", account, expected_status=409)
        client.request_json(
            "/api/v1/auth/login", "POST", {"email": account["email"], "password": password}
        )
        check_lesson(client, "Persisted desktop lesson", expected_lesson_count=5)
        check_calendar(client, "Persisted desktop lesson", report)
        if client.request_json("/api/v1/monthly-plans/2026-12") != saved_plan:
            raise AssertionError("Restarting changed the saved monthly plan.")
        if client.request_json(resource_path) != resources:
            raise AssertionError("Restarting changed saved resource assignments or cost snapshots.")
        for path, roster in rosters.items():
            if client.request_json(path) != roster:
                raise AssertionError("Restarting changed saved attendance, moves, or trial fees.")
        if client.request_json("/api/v1/billing?month=2026-12") != billing:
            raise AssertionError("Restarting changed charges, receipts, or allocated balances.")
        if client.request_json("/api/v1/reconciliation?month=2026-12") != reconciliation:
            raise AssertionError("Restarting changed missed-lesson decisions or reversal history.")
        if client.request_json("/api/v1/reports?month=2026-12") != report:
            raise AssertionError("Restarting changed expenses or lesson figures.")
        session = client.request_json("/api/v1/auth/session")
        client.request_json(
            "/api/v1/auth/logout",
            "POST",
            csrf_token=required_string(session, "csrf_token"),
            expected_status=204,
        )
    finally:
        restarted.stop()

    restore_result = run_recovery_command(
        executable, workspace / "restore", data_directory, archive, restore=True
    )
    safety_backup = Path(required_string(restore_result, "safety_backup"))
    if not safety_backup.is_file() or safety_backup == archive:
        raise AssertionError("Restore did not retain a separate pre-restore safety backup.")
    if hashlib.sha256(archive.read_bytes()).digest() != archive_digest:
        raise AssertionError("Restore modified the source backup.")
    restored = FrozenApplication(executable, workspace / "restored-launch", data_directory)
    try:
        restored_url = restored.start()
        archived_client.base_url = restored_url
        archived_client.request_json("/api/v1/auth/session", expected_status=401)
        client = ApplicationClient(restored_url)
        if client.request_json("/api/v1/auth/status").get("setup_required") is not False:
            raise AssertionError("Restore lost the account or required setup again.")
        client.request_json(
            "/api/v1/auth/login", "POST", {"email": account["email"], "password": password}
        )
        if client.request_json("/api/v1/auth/session").get("user") != archived_session.get("user"):
            raise AssertionError("Restore changed the saved owner account.")
        check_lesson(client, "Adult group", expected_lesson_count=5)
        check_calendar(client, "Adult group", report)
        snapshots = {
            "/api/v1/monthly-plans/2026-12": saved_plan,
            resource_path: resources,
            **rosters,
            "/api/v1/billing?month=2026-12": billing,
            "/api/v1/reconciliation?month=2026-12": reconciliation,
            "/api/v1/reports?month=2026-12": report,
        }
        for path, expected in snapshots.items():
            if client.request_json(path) != expected:
                raise AssertionError(f"Restore changed saved business records at {path}.")
    finally:
        restored.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the frozen desktop application.")
    parser.add_argument("executable", type=Path, help="Executable path or macOS .app directory.")
    options = parser.parse_args()
    executable = options.executable.resolve()
    if executable.suffix == ".app":
        executable = executable / "Contents" / "MacOS" / "ShuttleScholar"
    if not executable.is_file():
        parser.error("The packaged executable does not exist. Build it first.")
    with tempfile.TemporaryDirectory(prefix="shuttle-desktop-smoke-") as temporary_directory:
        workspace = Path(temporary_directory).resolve()
        try:
            verify_package(executable, workspace)
        except Exception:
            log_file = workspace / "business-data" / "desktop.log"
            if log_file.is_file():
                print(log_file.read_text(encoding="utf-8")[-8000:], file=sys.stderr)
            raise
    print(
        "Packaged assets, accounts, planning, resources, attendance, moves, trial fees, "
        "charges, receipts, payment retries, missed lessons, expenses, figures, "
        "persistence, backup, restore, session invalidation, CSRF, and shutdown verified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
