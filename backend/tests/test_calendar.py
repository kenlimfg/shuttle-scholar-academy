from datetime import UTC, date, datetime, timedelta
from typing import cast
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.lesson_resources.domain import ResourceKind
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import BusinessRecord, LessonRecord, UserRecord
from shuttle_scholar.scheduling.calendar import CalendarResponse
from tests.test_lesson_resources import Allocator, assignment
from tests.test_management import record_id
from tests.test_reporting import Reporter


class CalendarClient:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.client = client
        self.reporter = Reporter(client, owner)

    def read(self, month: str = "2026-12") -> CalendarResponse:
        response = self.client.get("/api/v1/calendar", params={"month": month})
        assert response.status_code == 200, response.text
        return CalendarResponse.model_validate(response.json())


@pytest.fixture
def calendar(client: TestClient, owner: SessionResponse) -> CalendarClient:
    return CalendarClient(client, owner)


def test_calendar_requires_a_session(client: TestClient) -> None:
    assert client.get("/api/v1/calendar?month=2026-12").status_code == 401


def test_sample_lesson_has_no_fabricated_financials(calendar: CalendarClient) -> None:
    response = calendar.read()
    assert response.month == "2026-12" and response.data_mode == "sample"
    assert response.business_timezone == "Asia/Singapore" and response.lesson_count == 1
    lesson = response.lessons[0]
    assert lesson.id == "sample-lesson-001" and lesson.participant_count == 6
    assert lesson.local_date == date(2026, 12, 5) and lesson.time_zone == "Asia/Singapore"
    assert lesson.workflow_month is None and lesson.figures is None
    assert response.days[0].lesson_count == 1 and response.days[0].participant_count == 6
    assert response.days[0].figures is None


def test_default_month_uses_business_local_clock(
    calendar: CalendarClient, application: FastAPI, owner: SessionResponse
) -> None:
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = "Pacific/Kiritimati"
    with patch("shuttle_scholar.scheduling.calendar.datetime") as clock:
        clock.now.return_value = datetime(2026, 11, 30, 11, tzinfo=UTC)
        response = calendar.client.get("/api/v1/calendar")
    assert response.status_code == 200
    assert response.json()["month"] == "2026-12"
    assert response.json()["today"] == "2026-12-01"
    assert response.json()["business_timezone"] == "Pacific/Kiritimati"


@pytest.mark.parametrize("month", ["", "2026-13", "2026-00", "26-12", "0000-01", "10000-01"])
def test_rejects_invalid_months(calendar: CalendarClient, month: str) -> None:
    assert calendar.client.get("/api/v1/calendar", params={"month": month}).status_code == 422


@pytest.mark.parametrize("month", ["2027-02", "0001-01", "9999-12"])
def test_empty_months_include_supported_date_bounds(calendar: CalendarClient, month: str) -> None:
    response = calendar.read(month)
    assert response.month == month
    assert response.lesson_count == 0 and response.lessons == [] and response.days == []


def test_legacy_month_boundaries_use_business_timezone(
    calendar: CalendarClient, application: FastAPI, owner: SessionResponse
) -> None:
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        for lesson_id, starts_at in [
            ("december-local", datetime(2026, 11, 30, 16, tzinfo=UTC)),
            ("january-local", datetime(2026, 12, 31, 16, tzinfo=UTC)),
        ]:
            session.add(
                LessonRecord(
                    id=lesson_id,
                    business_id=owner.user.business_id,
                    title="Boundary lesson",
                    starts_at=starts_at,
                    ends_at=starts_at + timedelta(hours=1),
                    venue_name=None,
                    participant_count=3,
                )
            )
    assert [lesson.id for lesson in calendar.read().lessons] == [
        "december-local",
        "sample-lesson-001",
    ]
    assert [lesson.id for lesson in calendar.read("2027-01").lessons] == ["january-local"]


def test_planned_dates_keep_snapshot_timezone_and_exclude_drafts_closed_and_inactive(
    calendar: CalendarClient, application: FastAPI, owner: SessionResponse
) -> None:
    biller = calendar.reporter.biller
    biller.planner.source(weekday=2, start="00:30", fee=6500)
    plan = biller.planner.generate("2026-12")
    assert calendar.read().lesson_count == 1
    plan = biller.planner.close(plan, "2026-12-29", "2026-12-29")
    plan = biller.attendance.confirm(plan)
    biller.planner.generate("2027-01")
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = "UTC"
        inactive = session.get(LessonRecord, (plan.lessons[-2].id, owner.user.business_id))
        assert inactive is not None
        inactive.source_active = False
    response = calendar.read()
    planned = [lesson for lesson in response.lessons if lesson.workflow_month is not None]
    assert [lesson.local_date.day for lesson in planned] == [1, 8, 15]
    assert planned[0].starts_at == datetime(2026, 11, 30, 16, 30, tzinfo=UTC)
    assert all(lesson.time_zone == "Asia/Singapore" for lesson in planned)
    assert all(lesson.workflow_month == "2026-12" for lesson in planned)
    assert response.business_timezone == "UTC"
    assert calendar.read("2026-11").lesson_count == calendar.read("2027-01").lesson_count == 0


def test_calendar_reports_confirmed_coverage_using_the_same_thresholds_as_assignments(
    calendar: CalendarClient, owner: SessionResponse
) -> None:
    biller = calendar.reporter.biller
    source = biller.planner.source(with_venue=True)
    allocator = Allocator(calendar.client, owner)
    court = allocator.court(source)
    confirmed = allocator.coach(name="Mei Lin")
    proposed = allocator.coach(name="Pending coach")
    plan = biller.planner.generate("2026-12")
    assert calendar.read().plan_status == "draft"
    allocator.save(
        allocator.read(plan.lessons[0].id),
        players_per_court_override=1,
        players_per_coach_override=1,
        assignments=[
            assignment("court", court),
            assignment("coach", confirmed),
            assignment("coach", proposed, "proposed"),
        ],
    )
    plan = biller.attendance.confirm(biller.planner.read(plan.month))
    response = calendar.read()
    assert response.plan_status == "confirmed"
    lesson = next(item for item in response.lessons if item.id == plan.lessons[0].id)
    capacities = {item.kind: item.shortfall for item in allocator.read(lesson.id).capacity}
    assert lesson.coach_names == ["Mei Lin"]
    assert lesson.court_names == [court["name"]]
    assert lesson.courts_short == capacities[ResourceKind.COURT] == 1
    assert lesson.coaches_short == capacities[ResourceKind.COACH] == 1


def test_calendar_reuses_reporting_figures_and_updates_operational_headcounts(
    calendar: CalendarClient, owner: SessionResponse
) -> None:
    reporter = calendar.reporter
    biller = reporter.biller
    source = biller.planner.source(fee=6500, with_venue=True)
    allocator = Allocator(calendar.client, owner)
    court = allocator.court(source, rate=4000)
    plan = biller.planner.generate("2026-12")
    allocator.save(allocator.read(plan.lessons[0].id), assignments=[assignment("court", court)])
    plan = biller.attendance.confirm(biller.planner.exclude_first(biller.planner.read(plan.month)))
    reporter.expense(reporter.create("manual", lesson_id=plan.lessons[0].id, amount_minor=500))
    reporter.expense(reporter.create("general", amount_minor=3000))
    student = biller.catalog.create("students", name="Visitor")
    biller.attendance.roster(
        biller.attendance.add(biller.attendance.read(plan.lessons[1].id), record_id(student))
    )
    assert (
        biller.attendance.move(
            biller.attendance.read(plan.lessons[1].id),
            biller.attendance.read(plan.lessons[0].id),
            index=2,
        ).status_code
        == 200
    )
    biller.attendance.roster(
        biller.attendance.mark(biller.attendance.read(plan.lessons[0].id), "absent", index=1)
    )
    biller.detail(biller.generate())
    report = reporter.read()
    response = calendar.read()
    assert response.lesson_count == 5
    assert [lesson.participant_count for lesson in response.lessons] == [6, 2, 2, 2, 2]
    for lesson in response.lessons:
        if lesson.workflow_month is not None:
            assert lesson.figures == [row for row in report.lessons if row.lesson_id == lesson.id]
    report_days = {day.date: day.figures for day in report.days}
    for day in response.days:
        assert day.lesson_count == 1
        if day.date != date(2026, 12, 5):
            assert day.participant_count == 2
            assert day.figures == report_days[day.date]
            assert day.figures is not None and day.figures[0].general_expense_minor == 0


def test_mixed_legacy_day_keeps_counts_and_marks_day_financials_unknown(
    calendar: CalendarClient,
) -> None:
    biller = calendar.reporter.biller
    biller.planner.source(weekday=6, fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    response = calendar.read()
    mixed_day = response.days[0]
    assert mixed_day.date == date(2026, 12, 5)
    assert mixed_day.lesson_count == 2 and mixed_day.participant_count == 8
    assert mixed_day.figures is None
    assert response.lessons[1].figures is not None
    assert all(day.figures is not None for day in response.days[1:])


def test_coaches_can_read_calendar_without_financials_and_businesses_are_isolated(
    calendar: CalendarClient, application: FastAPI, owner: SessionResponse
) -> None:
    biller = calendar.reporter.biller
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.role = "coach"
    response = calendar.read()
    assert response.lesson_count == 5
    assert all(lesson.figures is None for lesson in response.lessons)
    assert response.plan_status is None
    assert all(
        lesson.courts_short is None and lesson.coaches_short is None for lesson in response.lessons
    )
    assert all(day.figures is None for day in response.days)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other academy", timezone="UTC"))
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = "other"
        user.role = "owner"
    isolated = calendar.read()
    assert isolated.business_timezone == "UTC"
    assert isolated.lesson_count == 0 and isolated.lessons == [] and isolated.days == []


def test_moved_booking_preserves_separate_currencies_in_lesson_and_day_figures(
    calendar: CalendarClient, application: FastAPI, owner: SessionResponse
) -> None:
    reporter = calendar.reporter
    biller = reporter.biller
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.currency = "USD"
    january = biller.attendance.confirm(
        biller.planner.exclude_first(biller.planner.generate("2027-01"))
    )
    assert (
        biller.attendance.move(
            biller.attendance.read(december.lessons[0].id),
            biller.attendance.read(january.lessons[0].id),
        ).status_code
        == 200
    )
    response = calendar.read("2027-01")
    first = response.lessons[0]
    assert first.figures is not None
    assert [figure.currency for figure in first.figures] == ["SGD", "USD"]
    assert [figure.attributable_income_minor for figure in first.figures] == [6500, 6500]
    assert response.days[0].figures == reporter.read("2027-01").days[0].figures
