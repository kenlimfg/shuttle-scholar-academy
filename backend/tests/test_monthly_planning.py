from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import select

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import BusinessRecord, MonthlyPlanRecord, UserRecord
from shuttle_scholar.planning.domain import PlanStatus
from shuttle_scholar.planning.schemas import MonthlyPlanResponse
from tests.support import OWNER_PASSWORD
from tests.test_management import CatalogClient, record_id


@dataclass
class Source:
    class_type: dict[str, object]
    slot: dict[str, object]
    students: list[dict[str, object]]
    venue: dict[str, object] | None


class Planner:
    def __init__(self, catalog: CatalogClient) -> None:
        self.catalog = catalog
        self.client = catalog.client

    def source(
        self,
        *,
        weekday: int = 1,
        start: str = "19:00",
        duration: int = 60,
        fee: int | None = None,
        with_venue: bool = False,
    ) -> Source:
        class_type = self.catalog.create(
            "class-types",
            name="Adult group",
            fee_unit="lesson",
            fee_scope="student",
            fee_amount_minor=fee,
            players_per_court=6,
            players_per_coach=6,
        )
        venue = self.catalog.create("venues", name="Original hall") if with_venue else None
        slot = self.catalog.create(
            "recurring-slots",
            name="Weekly group",
            class_type_id=record_id(class_type),
            venue_id=record_id(venue) if venue is not None else None,
            weekday=weekday,
            start_time=start,
            duration_minutes=duration,
        )
        students = [
            self.catalog.create("students", name=name, recurring_slot_ids=[record_id(slot)])
            for name in ("Student A", "Student B")
        ]
        return Source(class_type, slot, students, venue)

    def request(self, month: str, suffix: str, body: dict[str, object]) -> httpx.Response:
        method = "PUT" if suffix in {"selections", "closures", "replies"} else "POST"
        response: httpx.Response = self.client.request(
            method,
            f"/api/v1/monthly-plans/{month}/{suffix}",
            json=body,
            headers=self.catalog.headers,
        )
        return response

    def generate(self, month: str, version: int | None = None) -> MonthlyPlanResponse:
        return self.plan(self.request(month, "generate", {"version": version}))

    def read(self, month: str) -> MonthlyPlanResponse:
        return self.plan(self.client.get(f"/api/v1/monthly-plans/{month}"))

    def exclude_first(self, plan: MonthlyPlanResponse) -> MonthlyPlanResponse:
        lesson = plan.lessons[0]
        return self.plan(
            self.request(
                plan.month,
                "selections",
                {
                    "version": plan.version,
                    "selections": [
                        {
                            "lesson_id": lesson.id,
                            "student_id": lesson.participants[0].student_id,
                            "included": False,
                        }
                    ],
                },
            )
        )

    def close(
        self,
        plan: MonthlyPlanResponse,
        start: str,
        end: str,
        *,
        closed: bool = True,
        slot_id: str | None = None,
    ) -> MonthlyPlanResponse:
        return self.plan(
            self.request(
                plan.month,
                "closures",
                {
                    "version": plan.version,
                    "start_date": start,
                    "end_date": end,
                    "recurring_slot_id": slot_id,
                    "closed": closed,
                },
            )
        )

    @staticmethod
    def plan(response: httpx.Response) -> MonthlyPlanResponse:
        assert response.status_code == 200, response.text
        return MonthlyPlanResponse.model_validate(response.json())


@pytest.fixture
def catalog(client: TestClient, owner: SessionResponse) -> CatalogClient:
    return CatalogClient(client, owner)


@pytest.fixture
def planner(catalog: CatalogClient) -> Planner:
    return Planner(catalog)


def test_monthly_replies_are_per_student_survive_rebuild_and_can_arrive_after_publication(
    planner: Planner,
) -> None:
    source = planner.source()
    month = "2026-12"
    plan = planner.generate(month)
    assert all(not row.reply_confirmed for lesson in plan.lessons for row in lesson.participants)
    reply = {
        "version": plan.version,
        "student_id": record_id(source.students[0]),
        "recurring_slot_id": record_id(source.slot),
        "confirmed": True,
    }
    skipped = planner.plan(planner.request(month, "replies", {**reply, "include_all": False}))
    assert all(lesson.participant_count == 1 for lesson in skipped.lessons)
    assert all(lesson.participants[0].reply_confirmed for lesson in skipped.lessons)
    assert planner.request(month, "replies", reply).status_code == 409
    rebuilt = planner.generate(month, skipped.version)
    published = planner.plan(planner.request(month, "confirm", {"version": rebuilt.version}))
    assert all(not lesson.participants[0].included for lesson in published.lessons)
    assert all(not lesson.participants[1].reply_confirmed for lesson in published.lessons)
    late = planner.plan(
        planner.request(
            month,
            "replies",
            {**reply, "version": published.version, "student_id": record_id(source.students[1])},
        )
    )
    assert all(lesson.participants[1].reply_confirmed for lesson in late.lessons)
    assert all(lesson.participant_count == 1 for lesson in late.lessons)
    assert (
        planner.request(
            month, "replies", {**reply, "version": late.version, "include_all": True}
        ).status_code
        == 409
    )
    january = planner.generate("2027-01")
    assert all(lesson.participant_count == 2 for lesson in january.lessons)
    assert not any(row.reply_confirmed for lesson in january.lessons for row in lesson.participants)


def test_unanswered_student_confirms_three_of_four_published_dates_and_is_billed_for_three(
    planner: Planner,
) -> None:
    source = planner.source(fee=6500)
    month = "2026-12"
    draft = planner.generate(month)
    plan = planner.plan(planner.request(month, "confirm", {"version": draft.version}))
    assert len(plan.lessons) == 4
    student_id = record_id(source.students[0])
    reply: dict[str, object] = {
        "student_id": student_id,
        "recurring_slot_id": record_id(source.slot),
        "version": plan.version,
        "confirmed": True,
        "expected_lesson_ids": [lesson.id for lesson in plan.lessons[1:]],
    }
    first, second = plan.lessons[:2]
    assert all(
        row.late_selection_editable for lesson in plan.lessons for row in lesson.participants
    )
    plan = planner.plan(planner.request(month, "replies", reply))
    assert [lesson.participant_count for lesson in plan.lessons] == [1, 2, 2, 2]
    assert all(
        lesson.participants[1].included and not lesson.participants[1].reply_confirmed
        for lesson in plan.lessons
    )
    billing = planner.client.post(
        f"/api/v1/billing/{month}/generate",
        headers=planner.catalog.headers,
        json={"include_court_costs": False},
    )
    assert billing.status_code == 200, billing.text
    assert [(bill["student_id"], bill["balance_minor"]) for bill in billing.json()["bills"]] == [
        (student_id, 19500)
    ]
    # Reopening a reply cannot let the operator silently erase an issued charge.
    opened = planner.plan(
        planner.request(
            month,
            "replies",
            {
                **reply,
                "version": planner.read(month).version,
                "confirmed": False,
                "expected_lesson_ids": None,
            },
        )
    )
    assert not opened.lessons[1].participants[0].late_selection_editable
    invalid = planner.request(
        month, "replies", {**reply, "version": opened.version, "expected_lesson_ids": [first.id]}
    )
    assert invalid.status_code == 409
    assert planner.read(month) == opened
    # An attendance mark also protects the saved date, even for an unbilled student.
    other = second.participants[1]
    roster = planner.client.get(f"/api/v1/lessons/{second.id}/attendance").json()
    marked = planner.client.put(
        f"/api/v1/participants/{other.id}/attendance",
        headers=planner.catalog.headers,
        json={"version": roster["version"], "attendance_status": "present", "attendance_note": ""},
    )
    assert marked.status_code == 200
    current = planner.read(month)
    removed = planner.request(
        month,
        "replies",
        {
            **reply,
            "student_id": other.student_id,
            "version": current.version,
            "expected_lesson_ids": [],
        },
    )
    assert removed.status_code == 409
    assert planner.read(month) == current


def test_one_date_lesson_publishes_only_that_date_and_retries_without_duplicate_records(
    planner: Planner,
) -> None:
    source = planner.source(fee=6500)
    month = "2026-12"
    body: dict[str, object] = {
        "request_id": str(uuid4()),
        "local_date": "2026-12-03",
        "title": "One-off Thursday",
        "start_time": "10:00",
        "duration_minutes": 60,
        "class_type_id": record_id(source.class_type),
        "venue_id": None,
        "student_ids": [record_id(source.students[0])],
    }
    first = planner.request(month, "lessons", body)
    assert first.status_code == 201, first.text
    lesson_id = first.json()["id"]
    retry = planner.request(month, "lessons", body)
    assert retry.status_code == 201 and retry.json() == first.json()
    assert planner.request(month, "lessons", {**body, "coach_ids": []}).json() == first.json()
    assert planner.request(month, "lessons", {**body, "title": "Changed"}).status_code == 409
    assert planner.client.get(f"/api/v1/monthly-plans/{month}").status_code == 404
    draft = planner.generate(month)
    assert draft.status == PlanStatus.DRAFT
    assert lesson_id not in [lesson.id for lesson in draft.lessons]
    planner.generate(month, draft.version)
    calendar = planner.client.get(f"/api/v1/calendar?month={month}").json()
    assert [lesson["id"] for lesson in calendar["lessons"] if lesson["workflow_month"]] == [
        lesson_id
    ]
    assert (
        planner.client.get(f"/api/v1/lessons/{lesson_id}/resources").json()["lesson"]["plan_status"]
        == "confirmed"
    )
    roster = planner.client.get(f"/api/v1/lessons/{lesson_id}/attendance").json()
    assert [row["student_id"] for row in roster["participants"]] == body["student_ids"]
    assert (
        planner.client.get(f"/api/v1/attendance-lessons?month={month}").json()["items"][0]["id"]
        == lesson_id
    )
    assert planner.request("2027-01", "lessons", body).status_code == 422


def test_usual_teaching_coaches_apply_to_new_dates_only_and_retries_preserve_assignments(
    planner: Planner,
) -> None:
    catalog = planner.catalog
    source = planner.source()
    old = planner.generate("2026-11")
    teacher = catalog.create(
        "coaches", name="Regular teacher", rate_unit="hour", rate_amount_minor=4400
    )
    substitute = catalog.create("coaches", name="Other teacher", rate_unit="lesson")
    slot = catalog.update("recurring-slots", source.slot, usual_coach_ids=[record_id(teacher)])
    assert slot["usual_coach_ids"] == [record_id(teacher)]
    legacy = {key: value for key, value in slot.items() if key != "usual_coach_ids"}
    slot = catalog.update("recurring-slots", legacy, notes="Changed by an older client")
    assert slot["usual_coach_ids"] == [record_id(teacher)]
    assert catalog.update_response("coaches", teacher, is_active=False).status_code == 409
    assert (
        catalog.update_response(
            "recurring-slots", slot, usual_coach_ids=[record_id(teacher), record_id(teacher)]
        ).status_code
        == 422
    )
    assert (
        catalog.update_response("recurring-slots", slot, usual_coach_ids=["missing"]).status_code
        == 404
    )
    old = planner.generate(old.month, old.version)
    original = planner.client.get(f"/api/v1/lessons/{old.lessons[0].id}/resources").json()
    assert original["assignments"] == []
    new = planner.generate("2026-12")
    first_id = new.lessons[0].id
    detail = planner.client.get(f"/api/v1/lessons/{first_id}/resources").json()
    assert [
        (row["resource_id"], row["status"], row["estimated_cost_minor"])
        for row in detail["assignments"]
    ] == [(record_id(teacher), "confirmed", 4400)]
    catalog.update("recurring-slots", slot, usual_coach_ids=[record_id(substitute)])
    planner.generate(new.month, new.version)
    assert (
        planner.client.get(f"/api/v1/lessons/{first_id}/resources").json()["assignments"]
        == detail["assignments"]
    )
    private = {
        "request_id": str(uuid4()),
        "local_date": "2026-12-30",
        "title": "Private mixed doubles",
        "start_time": "17:00",
        "duration_minutes": 60,
        "class_type_id": record_id(source.class_type),
        "venue_id": None,
        "student_ids": [],
        "coach_ids": [record_id(teacher), record_id(substitute)],
    }
    created = planner.request(new.month, "lessons", private)
    assert created.status_code == 201
    assert planner.request(new.month, "lessons", private).json() == created.json()
    assert planner.request(new.month, "lessons", {**private, "coach_ids": []}).status_code == 409
    assignments = planner.client.get(f"/api/v1/lessons/{created.json()['id']}/resources").json()[
        "assignments"
    ]
    assert sorted(row["resource_id"] for row in assignments) == sorted(
        [record_id(teacher), record_id(substitute)]
    )
    assert all(row["status"] == "confirmed" for row in assignments)


@pytest.mark.parametrize(
    ("month", "weekday", "days"),
    [
        ("2026-11", 1, [2, 9, 16, 23, 30]),
        ("2026-12", 1, [7, 14, 21, 28]),
        ("2028-02", 2, [1, 8, 15, 22, 29]),
    ],
)
def test_expands_real_month_dates_and_snapshots_unset_values(
    planner: Planner, month: str, weekday: int, days: list[int]
) -> None:
    source = planner.source(weekday=weekday)
    plan = planner.generate(month)
    assert plan.version == 1 and plan.status == PlanStatus.DRAFT
    assert plan.business_timezone == "Asia/Singapore" and plan.currency == "SGD"
    assert [lesson.local_date.day for lesson in plan.lessons] == days
    for lesson in plan.lessons:
        assert lesson.recurring_slot_id == record_id(source.slot)
        assert lesson.title == "Weekly group" and lesson.class_type_name == "Adult group"
        assert lesson.venue_name is None and lesson.fee_amount_minor is None
        assert lesson.starts_at.hour == 11 and lesson.ends_at.hour == 12
        assert lesson.starts_at.utcoffset() == timedelta(0)
        assert lesson.participant_count == 2
        assert all(
            row.included and row.source_active and row.effective_included
            for row in lesson.participants
        )
    assert len(planner.client.get("/api/v1/lessons").json()["lessons"]) == 1


def test_local_month_membership_is_independent_of_utc_month_boundary(planner: Planner) -> None:
    planner.source(weekday=2, start="00:30")
    plan = planner.generate("2026-12")
    first = plan.lessons[0]
    assert first.local_date == date(2026, 12, 1)
    assert first.starts_at == datetime(2026, 11, 30, 16, 30, tzinfo=UTC)
    assert len(plan.lessons) == 5


def test_null_generation_never_rebuilds_and_explicit_rebuild_preserves_identity_and_exclusions(
    planner: Planner,
) -> None:
    source = planner.source()
    original = planner.generate("2026-12")
    excluded = planner.exclude_first(original)
    source.slot = planner.catalog.update("recurring-slots", source.slot, start_time="20:00")
    source.students[0] = planner.catalog.update(
        "students", source.students[0], name="Renamed student", billing_frequency="after_lesson"
    )
    assert planner.generate("2026-12") == excluded
    rebuilt = planner.generate("2026-12", excluded.version)
    assert rebuilt.version == excluded.version + 1
    assert [row.id for row in rebuilt.lessons] == [row.id for row in original.lessons]
    original_ids = {
        (row.id, participant.student_id): participant.id
        for row in original.lessons
        for participant in row.participants
    }
    assert {
        (row.id, participant.student_id): participant.id
        for row in rebuilt.lessons
        for participant in row.participants
    } == original_ids
    first = rebuilt.lessons[0]
    assert first.starts_at.hour == 12 and first.participant_count == 1
    changed = next(
        row for row in first.participants if row.student_id == record_id(source.students[0])
    )
    assert changed.student_name == "Renamed student"
    assert changed.billing_frequency.value == "after_lesson"
    assert changed.included is False and changed.effective_included is False


def test_closures_and_reopening_do_not_change_saved_student_exclusions(planner: Planner) -> None:
    source = planner.source()
    second_source = planner.source(weekday=1)
    initial = planner.generate("2026-12")
    own = next(
        lesson for lesson in initial.lessons if lesson.recurring_slot_id == record_id(source.slot)
    )
    excluded = planner.plan(
        planner.request(
            initial.month,
            "selections",
            {
                "version": initial.version,
                "selections": [
                    {
                        "lesson_id": own.id,
                        "student_id": own.participants[0].student_id,
                        "included": False,
                    }
                ],
            },
        )
    )
    closed = planner.close(excluded, "2026-12-01", "2026-12-31", slot_id=record_id(source.slot))
    for lesson in closed.lessons:
        if lesson.recurring_slot_id == record_id(source.slot):
            assert lesson.is_closed and lesson.participant_count == 0
            assert all(not row.effective_included for row in lesson.participants)
        else:
            assert lesson.recurring_slot_id == record_id(second_source.slot)
            assert not lesson.is_closed and lesson.participant_count == 2
    rebuilt = planner.generate(closed.month, closed.version)
    reopened = planner.close(rebuilt, "2026-12-01", "2026-12-31", closed=False)
    first = next(lesson for lesson in reopened.lessons if lesson.id == own.id)
    assert not first.is_closed and first.participant_count == 1
    assert first.participants[0].included is False
    assert first.participants[0].effective_included is False
    assert first.participants[1].included is True
    assert first.participants[1].effective_included is True


def test_source_archive_and_restore_keep_participant_choices_and_ids(planner: Planner) -> None:
    source = planner.source()
    excluded = planner.exclude_first(planner.generate("2026-12"))
    source.students[0] = planner.catalog.update("students", source.students[0], is_active=False)
    removed_student = planner.generate(excluded.month, excluded.version)
    missing = next(
        row
        for row in removed_student.lessons[0].participants
        if row.student_id == record_id(source.students[0])
    )
    assert not missing.source_active and not missing.included and not missing.effective_included
    source.students[1] = planner.catalog.update("students", source.students[1], is_active=False)
    source.slot = planner.catalog.update("recurring-slots", source.slot, is_active=False)
    inactive = planner.generate(excluded.month, removed_student.version)
    assert len(inactive.lessons) == 4
    assert all(
        not lesson.source_active and lesson.participant_count == 0 for lesson in inactive.lessons
    )
    source.slot = planner.catalog.update("recurring-slots", source.slot, is_active=True)
    source.students = [
        planner.catalog.update("students", student, is_active=True) for student in source.students
    ]
    restored = planner.generate(excluded.month, inactive.version)
    assert [row.id for row in restored.lessons] == [row.id for row in excluded.lessons]
    assert restored.lessons[0].participants[0].id == excluded.lessons[0].participants[0].id
    assert restored.lessons[0].participants[0].source_active is True
    assert restored.lessons[0].participants[0].included is False
    assert restored.lessons[0].participants[0].effective_included is False
    assert restored.lessons[0].participant_count == 1


def test_removing_and_readding_enrolment_preserves_saved_exclusion(planner: Planner) -> None:
    source = planner.source()
    excluded = planner.exclude_first(planner.generate("2026-12"))
    source.students[0] = planner.catalog.update(
        "students", source.students[0], recurring_slot_ids=[]
    )
    removed = planner.generate(excluded.month, excluded.version)
    assert removed.lessons[0].participants[0].source_active is False
    source.students[0] = planner.catalog.update(
        "students", source.students[0], recurring_slot_ids=[record_id(source.slot)]
    )
    restored = planner.generate(excluded.month, removed.version)
    assert restored.lessons[0].participants[0].id == excluded.lessons[0].participants[0].id
    assert restored.lessons[0].participants[0].source_active is True
    assert restored.lessons[0].participants[0].included is False


def test_changed_weekday_retains_old_occurrences_and_does_not_close_new_dates(
    planner: Planner,
) -> None:
    source = planner.source()
    closed = planner.close(planner.generate("2026-12"), "2026-12-01", "2026-12-31")
    source.slot = planner.catalog.update("recurring-slots", source.slot, weekday=2)
    changed = planner.generate(closed.month, closed.version)
    assert len(changed.lessons) == 9
    assert len([row for row in changed.lessons if row.source_active]) == 5
    assert all(not row.is_closed for row in changed.lessons if row.source_active)
    assert {row.id for row in changed.lessons if not row.source_active} == {
        row.id for row in closed.lessons
    }
    source.slot = planner.catalog.update("recurring-slots", source.slot, weekday=1)
    restored = planner.generate(changed.month, changed.version)
    assert {row.id for row in restored.lessons if row.source_active} == {
        row.id for row in closed.lessons
    }
    assert all(row.is_closed for row in restored.lessons if row.source_active)


def test_invalid_selection_batch_is_atomic_and_cannot_target_another_month(
    planner: Planner,
) -> None:
    planner.source()
    plan = planner.generate("2026-12")
    first = plan.lessons[0]
    valid = {
        "lesson_id": first.id,
        "student_id": first.participants[0].student_id,
        "included": False,
    }
    missing = {**valid, "student_id": "missing"}
    response = planner.request(
        plan.month, "selections", {"version": plan.version, "selections": [valid, missing]}
    )
    assert response.status_code == 404
    assert planner.read(plan.month) == plan
    assert (
        planner.request(
            plan.month, "selections", {"version": plan.version, "selections": [valid, valid]}
        ).status_code
        == 422
    )
    other_month = planner.generate("2027-01")
    wrong_month = {**valid, "lesson_id": other_month.lessons[0].id}
    assert (
        planner.request(
            plan.month, "selections", {"version": plan.version, "selections": [valid, wrong_month]}
        ).status_code
        == 404
    )
    assert planner.read(plan.month) == plan


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-11-30", "2026-12-01"),
        ("2026-12-31", "2027-01-01"),
        ("2026-12-10", "2026-12-09"),
    ],
)
def test_invalid_closure_ranges_do_not_change_the_plan(
    planner: Planner, start: str, end: str
) -> None:
    planner.source()
    plan = planner.generate("2026-12")
    response = planner.request(
        plan.month,
        "closures",
        {
            "version": plan.version,
            "start_date": start,
            "end_date": end,
            "recurring_slot_id": None,
            "closed": True,
        },
    )
    assert response.status_code == 422
    assert planner.read(plan.month) == plan


def test_confirmation_freezes_snapshots_and_only_open_active_lessons_enter_schedule(
    planner: Planner, application: FastAPI, owner: SessionResponse
) -> None:
    source = planner.source(fee=6500, with_venue=True)
    excluded = planner.exclude_first(planner.generate("2026-12"))
    closed = planner.close(excluded, "2026-12-25", "2026-12-31")
    confirmed = planner.plan(planner.request(closed.month, "confirm", {"version": closed.version}))
    assert confirmed.status == PlanStatus.CONFIRMED
    schedule = planner.client.get("/api/v1/lessons").json()["lessons"]
    assert len(schedule) == 4
    assert any(row["id"] == "sample-lesson-001" for row in schedule)
    assert confirmed.lessons[-1].id not in {row["id"] for row in schedule}
    source.class_type = planner.catalog.update(
        "class-types", source.class_type, fee_amount_minor=0, name="New type"
    )
    source.slot = planner.catalog.update(
        "recurring-slots", source.slot, start_time="21:00", name="New title"
    )
    source.students[0] = planner.catalog.update(
        "students", source.students[0], name="New name", billing_frequency="after_lesson"
    )
    assert source.venue is not None
    source.venue = planner.catalog.update("venues", source.venue, name="New hall")
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = "UTC"
        business.currency = "USD"
    assert planner.read(confirmed.month) == confirmed
    assert planner.generate(confirmed.month) == confirmed
    bodies: dict[str, dict[str, object]] = {
        "generate": {"version": confirmed.version},
        "confirm": {"version": confirmed.version},
        "selections": {"version": confirmed.version, "selections": []},
        "closures": {
            "version": confirmed.version,
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "recurring_slot_id": None,
            "closed": False,
        },
    }
    for suffix, body in bodies.items():
        response = planner.request(confirmed.month, suffix, body)
        assert response.status_code == 409 and response.json()["code"] == "conflict"
    assert planner.read(confirmed.month) == confirmed
    assert confirmed.business_timezone == "Asia/Singapore" and confirmed.currency == "SGD"
    assert confirmed.lessons[0].fee_amount_minor == 6500
    assert confirmed.lessons[0].venue_name == "Original hall"


def test_stale_commands_do_not_overwrite_current_draft(planner: Planner) -> None:
    planner.source()
    plan = planner.generate("2026-12")
    updated = planner.exclude_first(plan)
    response = planner.request(plan.month, "generate", {"version": plan.version})
    assert response.status_code == 409 and response.json()["code"] == "stale_version"
    assert planner.read(plan.month) == updated


def test_invalid_rebuild_keeps_the_previous_draft_unchanged(
    planner: Planner, application: FastAPI, owner: SessionResponse
) -> None:
    planner.source()
    original = planner.exclude_first(planner.generate("2026-12"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = "Unknown/Timezone"
    response = planner.request(original.month, "generate", {"version": original.version})
    assert response.status_code == 422
    assert planner.read(original.month) == original
    assert planner.generate(original.month) == original


def test_concurrent_creation_is_idempotent_and_concurrent_rebuild_has_one_winner(
    planner: Planner, application: FastAPI
) -> None:
    planner.source()
    with (
        closing(
            TestClient(application, base_url="http://127.0.0.1", client=("127.0.0.1", 2))
        ) as other,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        other.cookies.set(SESSION_COOKIE, planner.client.cookies[SESSION_COOKIE])
        url = "/api/v1/monthly-plans/2026-12/generate"
        first = executor.submit(
            planner.client.post, url, json={"version": None}, headers=planner.catalog.headers
        )
        second = executor.submit(
            other.post, url, json={"version": None}, headers=planner.catalog.headers
        )
        one, two = first.result(), second.result()
        assert one.status_code == two.status_code == 200
        assert one.json() == two.json()
        first = executor.submit(
            planner.client.post, url, json={"version": 1}, headers=planner.catalog.headers
        )
        second = executor.submit(
            other.post, url, json={"version": 1}, headers=planner.catalog.headers
        )
        assert sorted([first.result().status_code, second.result().status_code]) == [200, 409]
    assert planner.read("2026-12").version == 2
    database = cast(Database, application.state.database)
    with database.session_factory() as session:
        assert len(list(session.scalars(select(MonthlyPlanRecord)))) == 1


@pytest.mark.parametrize(
    ("timezone", "month", "weekday", "start", "duration", "message"),
    [
        ("Unknown/Timezone", "2026-12", 1, "19:00", 60, "Unsupported business timezone"),
        ("America/New_York", "2026-03", 7, "02:30", 60, "does not exist"),
        ("America/New_York", "2026-11", 7, "01:30", 60, "ambiguous"),
        ("America/New_York", "2026-03", 7, "01:00", 180, "clock change"),
        (
            "Asia/Singapore",
            "9999-12",
            date(9999, 12, 31).isoweekday(),
            "23:30",
            120,
            "supported date range",
        ),
        ("Asia/Singapore", "0001-01", 1, "00:30", 60, "supported date range"),
    ],
)
def test_unsupported_local_times_fail_without_creating_a_partial_plan(
    planner: Planner,
    application: FastAPI,
    owner: SessionResponse,
    timezone: str,
    month: str,
    weekday: int,
    start: str,
    duration: int,
    message: str,
) -> None:
    planner.source(weekday=weekday, start=start, duration=duration)
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = timezone
    response = planner.request(month, "generate", {"version": None})
    assert response.status_code == 422 and message in response.json()["detail"]
    assert planner.client.get(f"/api/v1/monthly-plans/{month}").status_code == 404


@pytest.mark.parametrize("month", ["0000-01", "2026-13", "2026-00", "2026-1", "２０２６-12"])
def test_invalid_months_are_validation_errors(planner: Planner, month: str) -> None:
    assert planner.request(month, "generate", {"version": None}).status_code == 422


def test_business_isolation_owner_permissions_and_csrf(
    planner: Planner, application: FastAPI
) -> None:
    source = planner.source()
    plan = planner.generate("2026-12")
    url = "/api/v1/monthly-plans/2026-12"
    assert planner.client.post(url + "/generate", json={"version": None}).status_code == 403
    assert (
        planner.client.post(
            url + "/generate",
            json={"version": None},
            headers={**planner.catalog.headers, "Origin": "https://foreign.example.com"},
        ).status_code
        == 403
    )
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other-business", name="Other academy", timezone="UTC"))
        session.flush()
        session.add(
            UserRecord(
                id="other-owner",
                business_id="other-business",
                display_name="Other owner",
                email="other@example.com",
                password_hash=PasswordHash.recommended().hash(OWNER_PASSWORD),
                role="owner",
                is_active=True,
            )
        )
    login = planner.client.post(
        "/api/v1/auth/login", json={"email": "other@example.com", "password": OWNER_PASSWORD}
    )
    assert login.status_code == 200
    other = Planner(CatalogClient(planner.client, SessionResponse.model_validate(login.json())))
    assert other.client.get(url).status_code == 404
    own = other.generate(plan.month)
    assert own.id != plan.id and own.lessons == []
    assert (
        other.request(
            own.month,
            "selections",
            {
                "version": own.version,
                "selections": [
                    {
                        "lesson_id": plan.lessons[0].id,
                        "student_id": plan.lessons[0].participants[0].student_id,
                        "included": False,
                    }
                ],
            },
        ).status_code
        == 404
    )
    assert (
        other.request(
            own.month,
            "closures",
            {
                "version": own.version,
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "recurring_slot_id": record_id(source.slot),
                "closed": True,
            },
        ).status_code
        == 404
    )
    assert other.read(own.month) == own
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, "other-owner")
        assert user is not None
        user.role = "coach"
    assert other.client.get(url).status_code == 403
    assert other.request(own.month, "generate", {"version": None}).status_code == 403
    assert other.client.get("/api/v1/lessons").status_code == 200
