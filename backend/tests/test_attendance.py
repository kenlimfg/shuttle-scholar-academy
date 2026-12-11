from concurrent.futures import ThreadPoolExecutor
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus
from shuttle_scholar.attendance.schemas import AttendanceResponse, MoveResponse
from shuttle_scholar.attendance.service import AttendanceService
from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    LessonParticipantRecord,
    LessonRecord,
    ParticipantMoveRecord,
    StudentRecord,
    UserRecord,
)
from shuttle_scholar.planning.schemas import MonthlyPlanResponse
from tests.support import restart_client
from tests.test_management import CatalogClient, record_id
from tests.test_monthly_planning import Planner


class AttendanceClient:
    def __init__(self, catalog: CatalogClient, *, confirm_replies: bool = False) -> None:
        self.catalog = catalog
        self.confirm_replies = confirm_replies
        self.planner = Planner(catalog)
        self.client = catalog.client

    def confirm(self, plan: MonthlyPlanResponse) -> MonthlyPlanResponse:
        if self.confirm_replies:
            members = {
                (lesson.recurring_slot_id, participant.student_id)
                for lesson in plan.lessons
                for participant in lesson.participants
                if participant.is_regular_enrolment and not participant.reply_confirmed
            }
            for slot_id, student_id in sorted(members):
                plan = self.planner.plan(
                    self.client.put(
                        f"/api/v1/monthly-plans/{plan.month}/replies",
                        json={
                            "version": plan.version,
                            "recurring_slot_id": slot_id,
                            "student_id": student_id,
                            "confirmed": True,
                        },
                        headers=self.catalog.headers,
                    )
                )
        return self.planner.plan(
            self.planner.request(plan.month, "confirm", {"version": plan.version})
        )

    def read(self, lesson_id: str) -> AttendanceResponse:
        return self.roster(self.client.get(f"/api/v1/lessons/{lesson_id}/attendance"))

    @staticmethod
    def roster(response: httpx.Response) -> AttendanceResponse:
        assert response.status_code in {200, 201}, response.text
        return AttendanceResponse.model_validate(response.json())

    def add(self, detail: AttendanceResponse, student_id: str, **fields: object) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/lessons/{detail.lesson.id}/participants",
            json={"version": detail.version, "student_id": student_id, "kind": "ad_hoc", **fields},
            headers=self.catalog.headers,
        )
        return response

    def mark(
        self, detail: AttendanceResponse, status: str, *, index: int = 0, note: str = ""
    ) -> httpx.Response:
        response: httpx.Response = self.client.put(
            f"/api/v1/participants/{detail.participants[index].id}/attendance",
            json={
                "version": detail.version,
                "attendance_status": status,
                "attendance_note": note,
            },
            headers=self.catalog.headers,
        )
        return response

    def move(
        self, source: AttendanceResponse, target: AttendanceResponse, *, index: int = 0
    ) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/participants/{source.participants[index].id}/move",
            json={
                "version": source.version,
                "target_lesson_id": target.lesson.id,
                "target_version": target.version,
            },
            headers=self.catalog.headers,
        )
        return response


@pytest.fixture
def attendance(client: TestClient, owner: SessionResponse) -> AttendanceClient:
    return AttendanceClient(CatalogClient(client, owner))


def test_calendar_marks_are_atomic_versioned_and_leave_notes_alone(
    attendance: AttendanceClient,
) -> None:
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    roster = attendance.read(plan.lessons[0].id)
    absent = attendance.roster(attendance.mark(roster, "absent", note="Called ahead"))
    first, second = absent.participants
    url = f"/api/v1/lessons/{roster.lesson.id}/attendance-marks"
    headers = attendance.catalog.headers
    invalid = attendance.client.put(
        url,
        headers=headers,
        json={
            "version": absent.version,
            "marks": [
                {"participant_id": second.id, "status": "present"},
                {"participant_id": "another-booking", "status": "present"},
            ],
        },
    )
    assert invalid.status_code == 409 and attendance.read(roster.lesson.id) == absent
    marks = {
        "version": absent.version,
        "marks": [{"participant_id": second.id, "status": "present"}],
    }
    marked = attendance.roster(attendance.client.put(url, headers=headers, json=marks))
    assert marked.participants[0] == first
    assert marked.participants[1].attendance_status == AttendanceStatus.PRESENT
    assert attendance.client.put(url, headers=headers, json=marks).status_code == 409
    undone = attendance.roster(
        attendance.client.put(
            url,
            headers=headers,
            json={
                "version": marked.version,
                "marks": [{"participant_id": second.id, "status": "unmarked"}],
            },
        )
    )
    assert undone.participants == absent.participants


def test_calendar_move_checks_the_complete_duration_of_a_sunday_replacement(
    attendance: AttendanceClient,
) -> None:
    source = attendance.planner.source(weekday=1, start="00:15")
    replacement = attendance.catalog.create(
        "recurring-slots",
        name="Sunday late class",
        class_type_id=record_id(source.class_type),
        weekday=7,
        start_time="23:30",
        duration_minutes=60,
    )
    attendance.confirm_replies = True
    plan = attendance.confirm(attendance.planner.generate("2092-01"))
    mondays = [row for row in plan.lessons if row.recurring_slot_id == record_id(source.slot)]
    sunday = next(
        row
        for row in plan.lessons
        if row.recurring_slot_id == record_id(replacement)
        and row.starts_at < mondays[1].starts_at < row.ends_at
    )
    roster = attendance.read(mondays[0].id)
    url = f"/api/v1/participants/{roster.participants[0].id}"
    options = attendance.client.get(url + "/advance-notice").json()
    assert sunday.id not in {item["lesson"]["id"] for item in options["lessons"]}
    refused = attendance.client.post(
        url + "/move",
        headers=attendance.catalog.headers,
        json={
            "version": roster.version,
            "target_version": attendance.read(sunday.id).version,
            "target_lesson_id": sunday.id,
            "same_week": True,
        },
    )
    assert refused.status_code == 409


def test_calendar_move_handles_the_last_supported_week(attendance: AttendanceClient) -> None:
    source = attendance.planner.source(weekday=1)
    attendance.catalog.create(
        "recurring-slots",
        name="Friday group",
        class_type_id=record_id(source.class_type),
        weekday=5,
        start_time="14:00",
        duration_minutes=60,
    )
    attendance.confirm_replies = True
    plan = attendance.confirm(attendance.planner.generate("9999-12"))
    monday = next(item for item in plan.lessons if item.local_date.isoformat() == "9999-12-27")
    friday = next(item for item in plan.lessons if item.local_date.isoformat() == "9999-12-31")
    student = attendance.read(monday.id).participants[0]
    options = attendance.client.get(f"/api/v1/participants/{student.id}/advance-notice")
    assert options.status_code == 200, options.text
    assert [item["lesson"]["id"] for item in options.json()["lessons"]] == [friday.id]


def test_calendar_move_crosses_month_but_not_week(attendance: AttendanceClient) -> None:
    # Monday in Singapore starts on Sunday in UTC. Week boundaries must remain local.
    source = attendance.planner.source(weekday=1, start="00:15", fee=6500)
    attendance.catalog.create(
        "recurring-slots",
        name="Replacement group",
        class_type_id=record_id(source.class_type),
        weekday=3,
        start_time="14:00",
        duration_minutes=60,
    )
    december = attendance.confirm(attendance.planner.generate("2091-12"))
    january = attendance.confirm(attendance.planner.generate("2092-01"))
    source_lesson = next(
        item for item in december.lessons if item.local_date.isoformat() == "2091-12-31"
    )
    roster = attendance.read(source_lesson.id)
    student = roster.participants[0]
    url = f"/api/v1/participants/{student.id}"
    waiting = attendance.client.get(url + "/advance-notice").json()
    assert waiting["reply_month"] == "2091-12" and waiting["lessons"] == []
    early = attendance.client.post(
        url + "/advance-notice",
        headers=attendance.catalog.headers,
        json={"version": roster.version, "bill_version": None, "carry_over": False},
    )
    assert early.status_code == 409 and "month plan" in early.json()["detail"]
    confirmed = attendance.client.put(
        "/api/v1/monthly-plans/2091-12/replies",
        headers=attendance.catalog.headers,
        json={
            "version": december.version,
            "recurring_slot_id": source_lesson.recurring_slot_id,
            "student_id": student.student_id,
            "confirmed": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    roster = attendance.read(source_lesson.id)
    options = attendance.client.get(url + "/advance-notice")
    assert options.status_code == 200, options.text
    assert "eligible for billing" in options.json()["payment_note"]
    targets = options.json()["lessons"]
    assert [item["lesson"]["id"] for item in targets] == [january.lessons[0].id]
    body = {"version": roster.version, "target_version": targets[0]["version"], "same_week": True}
    refused = attendance.client.post(
        url + "/move",
        headers=attendance.catalog.headers,
        json={**body, "target_lesson_id": january.lessons[-1].id},
    )
    assert refused.status_code == 409
    moved = attendance.client.post(
        url + "/move",
        headers=attendance.catalog.headers,
        json={**body, "target_lesson_id": january.lessons[0].id},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["target"]["participants"][0]["root_participant_id"] == student.id


def test_absence_and_corrections_preserve_booked_count_and_do_not_record_payment(
    attendance: AttendanceClient,
) -> None:
    attendance.planner.source(fee=6500)
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    original = attendance.read(plan.lessons[0].id)
    absent = attendance.roster(attendance.mark(original, "absent", note="Sick"))
    assert absent.participants[0].attendance_status == AttendanceStatus.ABSENT
    assert absent.participants[0].attendance_note == "Sick"
    assert absent.lesson.participant_count == original.lesson.participant_count == 2
    assert attendance.mark(original, "present").status_code == 409
    present = attendance.roster(attendance.mark(absent, "present", note="Arrived late"))
    cleared = attendance.roster(attendance.mark(present, "unmarked"))
    assert cleared.participants[0].id == original.participants[0].id
    assert cleared.participants[0].attendance_status == AttendanceStatus.UNMARKED
    assert cleared.participants[0].attendance_note == ""
    assert cleared.participants[0].fee_amount_minor == 6500
    assert not any("paid" in key or "payment" in key for key in cleared.model_dump())
    assert attendance.read(plan.lessons[0].id) == cleared


def test_additions_snapshot_prices_and_billing_without_changing_enrolments(
    attendance: AttendanceClient,
) -> None:
    source = attendance.planner.source(fee=6500)
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    detail = attendance.read(plan.lessons[0].id)
    student = attendance.catalog.create(
        "students", name="Visitor", billing_frequency="after_lesson"
    )
    before_student = attendance.client.get(f"/api/v1/students/{record_id(student)}").json()
    saved = attendance.roster(attendance.add(detail, record_id(student)))
    addition = next(row for row in saved.participants if row.student_id == record_id(student))
    assert addition.kind == "ad_hoc" and addition.fee_amount_minor == 6500
    assert addition.fee_unit == "lesson" and addition.fee_scope == "student"
    assert addition.fee_currency == "SGD" and addition.fee_duration_minutes == 60
    assert addition.billing_frequency == "after_lesson"
    assert addition.root_participant_id == addition.id and addition.previous_participant_id is None
    assert attendance.client.get(f"/api/v1/students/{record_id(student)}").json() == before_student
    attendance.catalog.update("class-types", source.class_type, fee_amount_minor=9999)
    trial_student = attendance.catalog.create("students", name="Free trial")
    saved = attendance.roster(
        attendance.add(
            saved,
            record_id(trial_student),
            kind="trial",
            fee_amount_minor=0,
            billing_frequency="after_lesson",
        )
    )
    trial = next(row for row in saved.participants if row.student_id == record_id(trial_student))
    assert trial.fee_amount_minor == 0 and trial.kind == "trial"
    assert saved.lesson.participant_count == 4
    assert attendance.add(saved, record_id(student)).status_code == 409
    assert attendance.planner.read(plan.month).lessons[1].participant_count == 2


@pytest.mark.parametrize("price", [None, -1, True, "6500", 1.5, 9007199254740992])
def test_trial_requires_explicit_nonnegative_safe_price(
    attendance: AttendanceClient, price: object
) -> None:
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    detail = attendance.read(plan.lessons[0].id)
    student = attendance.catalog.create("students", name="Trial")
    assert (
        attendance.add(detail, record_id(student), kind="trial", fee_amount_minor=price).status_code
        == 422
    )
    assert attendance.read(detail.lesson.id) == detail


def test_roster_changes_recalculate_capacity_and_invalidate_resource_and_plan_versions(
    attendance: AttendanceClient,
) -> None:
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    detail = attendance.read(plan.lessons[0].id)
    resources = attendance.client.get(f"/api/v1/lessons/{detail.lesson.id}/resources").json()
    for number in range(5):
        student = attendance.catalog.create("students", name=f"Visitor {number}")
        detail = attendance.roster(attendance.add(detail, record_id(student)))
    current = attendance.client.get(f"/api/v1/lessons/{detail.lesson.id}/resources").json()
    assert current["lesson"]["participant_count"] == 7
    assert all(row["required"] == 2 for row in current["capacity"])
    assert (
        attendance.client.put(
            f"/api/v1/lessons/{detail.lesson.id}/resources",
            json={
                "version": resources["version"],
                "assignments": [],
                "players_per_court_override": None,
                "players_per_coach_override": None,
            },
            headers=attendance.catalog.headers,
        ).status_code
        == 409
    )
    changed = attendance.planner.read(plan.month)
    assert changed.version > plan.version and changed.lessons[0].participant_count == 7


def test_cross_month_chain_reuses_excluded_identity_and_keeps_original_price_duration_and_root(
    attendance: AttendanceClient,
    application: FastAPI,
    settings: Settings,
) -> None:
    source = attendance.planner.source(fee=6500)
    attendance.catalog.update("class-types", source.class_type, fee_unit="hour")
    december = attendance.confirm(attendance.planner.generate("2026-12"))
    attendance.catalog.update("recurring-slots", source.slot, duration_minutes=90)
    january = attendance.planner.exclude_first(attendance.planner.generate("2027-01"))
    january = attendance.confirm(january)
    february = attendance.planner.exclude_first(attendance.planner.generate("2027-02"))
    february = attendance.confirm(february)
    original = attendance.read(december.lessons[0].id)
    original = attendance.roster(attendance.mark(original, "absent", note="Missed original"))
    target = attendance.read(january.lessons[0].id)
    assert not target.participants[0].included
    moved_response = attendance.move(original, target)
    assert moved_response.status_code == 200, moved_response.text
    moved = MoveResponse.model_validate(moved_response.json())
    root = moved.source.participants[0]
    replacement = moved.target.participants[0]
    assert root.booking_status == BookingStatus.MOVED and root.attendance_status == "absent"
    assert root.attendance_note == "Missed original" and root.included and root.source_active
    assert root.moved_to_participant_id == replacement.id
    assert root.moved_to_lesson_id == moved.target.lesson.id
    assert replacement.id == target.participants[0].id and not replacement.included
    assert replacement.operational_added and replacement.effective_included
    assert replacement.previous_participant_id == root.id
    assert replacement.root_participant_id == root.id
    assert replacement.fee_duration_minutes == root.fee_duration_minutes == 60
    assert replacement.fee_amount_minor == root.fee_amount_minor == 6500
    assert replacement.fee_unit == root.fee_unit == "hour"
    assert moved.source.lesson.participant_count == 1 and moved.target.lesson.participant_count == 2
    assert attendance.move(original, target).status_code == 409
    assert attendance.move(moved.source, attendance.read(february.lessons[0].id)).status_code == 409
    second_response = attendance.move(moved.target, attendance.read(february.lessons[0].id))
    assert second_response.status_code == 200, second_response.text
    second = MoveResponse.model_validate(second_response.json())
    final = second.target.participants[0]
    assert final.root_participant_id == root.id and final.previous_participant_id == replacement.id
    assert final.fee_duration_minutes == 60 and final.attendance_status == "unmarked"
    chain = [row for row in second.target.history if row.root_participant_id == root.id]
    assert len(chain) == 3 and sum(row.booking_status == "booked" for row in chain) == 1
    saved_december = attendance.planner.read(december.month)
    saved_january = attendance.planner.read(january.month)
    saved_february = attendance.planner.read(february.month)
    assert not saved_december.lessons[0].participants[0].effective_included
    assert not saved_january.lessons[0].participants[0].effective_included
    assert saved_february.lessons[0].participants[0].effective_included
    assert not saved_february.lessons[0].participants[0].included
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        assert len(list(session.scalars(select(ParticipantMoveRecord)))) == 2
    with restart_client(attendance.client, settings) as restarted:
        assert (
            attendance.roster(
                restarted.get(f"/api/v1/lessons/{second.target.lesson.id}/attendance")
            )
            == second.target
        )


def test_concurrent_moves_and_stale_destination_have_no_partial_updates(
    attendance: AttendanceClient,
) -> None:
    source = attendance.planner.source()
    other = attendance.planner.source(weekday=2)
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    source_lesson = next(
        row for row in plan.lessons if row.recurring_slot_id == record_id(source.slot)
    )
    targets = [row for row in plan.lessons if row.recurring_slot_id == record_id(other.slot)]
    original = attendance.read(source_lesson.id)
    first = attendance.read(targets[0].id)
    second = attendance.read(targets[1].id)
    changed = attendance.roster(attendance.mark(first, "present"))
    assert attendance.move(original, first).status_code == 409
    assert attendance.read(original.lesson.id) == original
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(lambda target: attendance.move(original, target), [changed, second])
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    saved_source = attendance.read(original.lesson.id)
    assert saved_source.participants[0].booking_status == "moved"
    destination_counts = [
        attendance.read(target.lesson.id).lesson.participant_count for target in (first, second)
    ]
    assert sorted(destination_counts) == [2, 3]


def test_drafts_closures_exclusions_present_and_occupied_targets_are_rejected(
    attendance: AttendanceClient,
) -> None:
    attendance.planner.source()
    draft = attendance.planner.generate("2026-12")
    assert attendance.client.get("/api/v1/attendance-lessons?month=2026-12").json()["items"] == []
    assert (
        attendance.client.get(f"/api/v1/lessons/{draft.lessons[0].id}/attendance").status_code
        == 409
    )
    draft = attendance.planner.exclude_first(draft)
    draft = attendance.planner.close(draft, "2026-12-28", "2026-12-28")
    plan = attendance.confirm(draft)
    assert (
        attendance.client.get(f"/api/v1/lessons/{plan.lessons[-1].id}/attendance").status_code
        == 409
    )
    excluded = attendance.read(plan.lessons[0].id)
    active = attendance.read(plan.lessons[1].id)
    assert attendance.mark(excluded, "absent").status_code == 409
    assert attendance.move(excluded, active).status_code == 409
    assert attendance.move(active, active).status_code == 409
    assert attendance.move(active, attendance.read(plan.lessons[2].id)).status_code == 409
    present = attendance.roster(attendance.mark(active, "present"))
    assert attendance.move(present, excluded).status_code == 409
    corrected = attendance.roster(attendance.mark(present, "unmarked"))
    assert attendance.move(corrected, excluded).status_code == 200
    moved = attendance.read(corrected.lesson.id)
    assert attendance.mark(moved, "present").status_code == 409
    assert attendance.mark(moved, "absent", note="Historical correction").status_code == 200


def test_permissions_business_isolation_csrf_and_duplicate_move_constraints(
    attendance: AttendanceClient,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    attendance.planner.source()
    plan = attendance.planner.generate("2026-12")
    plan = attendance.confirm(attendance.planner.exclude_first(plan))
    original = attendance.read(plan.lessons[1].id)
    target = attendance.read(plan.lessons[0].id)
    assert (
        attendance.client.put(
            f"/api/v1/participants/{original.participants[0].id}/attendance", json={}
        ).status_code
        == 403
    )
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other academy", timezone="UTC"))
        session.flush()
        session.add(
            StudentRecord(id="private-student", business_id="other", name="Private student")
        )
        session.add(
            LessonRecord(
                id="private-lesson",
                business_id="other",
                title="Private lesson",
                starts_at=original.lesson.starts_at,
                ends_at=original.lesson.ends_at,
                participant_count=1,
            )
        )
        session.add(
            LessonRecord(
                id="legacy",
                business_id=owner.user.business_id,
                title="Legacy aggregate",
                starts_at=original.lesson.starts_at,
                ends_at=original.lesson.ends_at,
                participant_count=6,
            )
        )
        session.flush()
        session.add(
            LessonParticipantRecord(
                id="private",
                business_id="other",
                lesson_id="private-lesson",
                student_id="private-student",
                student_name="Private student",
                billing_frequency="monthly",
            )
        )
    assert attendance.client.get("/api/v1/lessons/missing/attendance").status_code == 404
    assert attendance.client.get("/api/v1/lessons/private-lesson/attendance").status_code == 404
    assert attendance.client.get("/api/v1/lessons/legacy/attendance").status_code == 409
    listed = attendance.client.get("/api/v1/attendance-lessons?month=2026-12").json()["items"]
    assert {row["id"] for row in listed} == {row.id for row in plan.lessons}
    assert attendance.add(original, "private-student").status_code == 404
    assert (
        attendance.client.post(
            f"/api/v1/participants/{original.participants[0].id}/move",
            json={
                "version": original.version,
                "target_lesson_id": "private-lesson",
                "target_version": 1,
            },
            headers=attendance.catalog.headers,
        ).status_code
        == 404
    )
    assert (
        attendance.client.post(
            "/api/v1/participants/private/move",
            json={
                "version": 1,
                "target_lesson_id": original.lesson.id,
                "target_version": original.version,
            },
            headers=attendance.catalog.headers,
        ).status_code
        == 404
    )
    moved = attendance.move(original, target)
    assert moved.status_code == 200
    source_id = original.participants[0].id
    target_id = target.participants[0].id
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(
            ParticipantMoveRecord(
                source_participant_id=source_id,
                business_id=owner.user.business_id,
                target_participant_id=target.participants[1].id,
                root_participant_id=source_id,
            )
        )
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(
            ParticipantMoveRecord(
                source_participant_id=original.participants[1].id,
                business_id=owner.user.business_id,
                target_participant_id=target_id,
                root_participant_id=source_id,
            )
        )
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(
            ParticipantMoveRecord(
                source_participant_id=source_id,
                business_id="other",
                target_participant_id=target_id,
                root_participant_id=source_id,
            )
        )
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.role = "coach"
    assert attendance.client.get("/api/v1/attendance-lessons?month=2026-12").status_code == 403
    assert (
        attendance.client.get(f"/api/v1/lessons/{original.lesson.id}/attendance").status_code == 403
    )
    assert attendance.mark(original, "present").status_code == 403
    assert attendance.move(original, target).status_code == 403
    assert attendance.add(original, original.participants[0].student_id).status_code == 403


def test_concurrent_additions_and_attendance_do_not_overwrite_each_other(
    attendance: AttendanceClient,
    application: FastAPI,
) -> None:
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    original = attendance.read(plan.lessons[0].id)
    student = attendance.catalog.create("students", name="Visitor")
    with ThreadPoolExecutor(max_workers=2) as executor:
        adding = executor.submit(attendance.add, original, record_id(student))
        marking = executor.submit(attendance.mark, original, "absent")
        assert sorted([adding.result().status_code, marking.result().status_code]) in (
            [200, 409],
            [201, 409],
        )
    detail = attendance.read(original.lesson.id)
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        rows = list(
            session.scalars(
                select(LessonParticipantRecord).where(
                    LessonParticipantRecord.lesson_id == original.lesson.id
                )
            )
        )
        assert len(rows) == detail.lesson.participant_count
    assert detail.version == original.version + 1


@pytest.mark.parametrize("kind,price", [("ad_hoc", None), ("trial", 0)])
def test_addition_can_reuse_unused_exclusion_without_overwriting_planning_choice(
    attendance: AttendanceClient,
    kind: str,
    price: int | None,
) -> None:
    source = attendance.planner.source(fee=6500)
    plan = attendance.planner.exclude_first(attendance.planner.generate("2026-12"))
    plan = attendance.confirm(plan)
    original = attendance.read(plan.lessons[0].id)
    excluded = original.participants[0]
    saved = attendance.roster(
        attendance.add(
            original,
            excluded.student_id,
            kind=kind,
            fee_amount_minor=price,
        )
    )
    added = saved.participants[0]
    assert added.id == excluded.id and added.kind == kind
    assert not added.included and added.operational_added and added.effective_included
    assert added.root_participant_id == excluded.id and added.previous_participant_id is None
    assert added.fee_amount_minor == (6500 if price is None else price)
    assert saved.lesson.participant_count == 2
    assert attendance.add(saved, excluded.student_id).status_code == 409
    student = attendance.client.get(f"/api/v1/students/{excluded.student_id}").json()
    assert student["recurring_slot_ids"] == [record_id(source.slot)]
    saved_plan = attendance.planner.read(plan.month)
    assert not saved_plan.lessons[0].participants[0].included
    assert saved_plan.lessons[0].participants[0].effective_included


def test_response_snapshot_is_built_before_releasing_the_write_transaction(
    attendance: AttendanceClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attendance.planner.source()
    plan = attendance.confirm(attendance.planner.generate("2026-12"))
    original = attendance.read(plan.lessons[0].id)
    student = attendance.catalog.create("students", name="Immediately added")
    commit = AttendanceService.commit
    second_write_started = False

    def commit_then_write(service: AttendanceService) -> None:
        nonlocal second_write_started
        commit(service)
        if not second_write_started:
            second_write_started = True
            latest = attendance.read(original.lesson.id)
            assert attendance.add(latest, record_id(student)).status_code == 201

    monkeypatch.setattr(AttendanceService, "commit", commit_then_write)
    response = attendance.roster(attendance.mark(original, "absent"))
    assert response.version == original.version + 1
    assert response.lesson.participant_count == len(response.participants) == 2
    assert response.participants[0].attendance_status == "absent"
    latest = attendance.read(original.lesson.id)
    assert latest.version == original.version + 2
    assert latest.lesson.participant_count == len(latest.participants) == 3
