from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.lesson_resources.domain import AssignmentStatus, ResourceCost
from shuttle_scholar.lesson_resources.schemas import ResourcesResponse
from shuttle_scholar.main import create_app
from shuttle_scholar.management.domain import RateUnit
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    CoachRecord,
    LessonRecord,
    LessonResourceRecord,
    UserRecord,
)
from shuttle_scholar.planning.domain import PlanningValidationError
from tests.test_management import CatalogClient, record_id
from tests.test_monthly_planning import Planner, Source


class Allocator:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.client = client
        self.catalog = CatalogClient(client, owner)
        self.planner = Planner(self.catalog)

    def read(self, lesson_id: str) -> ResourcesResponse:
        return self.detail(self.client.get(f"/api/v1/lessons/{lesson_id}/resources"))

    def request(self, detail: ResourcesResponse, **changes: object) -> httpx.Response:
        body: dict[str, object] = {
            "version": detail.version,
            "players_per_court_override": detail.players_per_court_override,
            "players_per_coach_override": detail.players_per_coach_override,
            "assignments": [
                row.model_dump(
                    mode="json", include={"kind", "resource_id", "status", "rate_override"}
                )
                for row in detail.assignments
            ],
        }
        body.update(changes)
        response: httpx.Response = self.client.put(
            f"/api/v1/lessons/{detail.lesson.id}/resources", json=body, headers=self.catalog.headers
        )
        return response

    def save(self, detail: ResourcesResponse, **changes: object) -> ResourcesResponse:
        return self.detail(self.request(detail, **changes))

    def court(
        self, source: Source, name: str = "Court A", rate: int | None = 4000
    ) -> dict[str, object]:
        assert source.venue is not None
        return self.catalog.create(
            "courts",
            name=name,
            venue_id=record_id(source.venue),
            court_type="Standard",
            hourly_rate_minor=rate,
        )

    def coach(self, name: str = "Coach A", rate: int | None = 6000) -> dict[str, object]:
        return self.catalog.create("coaches", name=name, rate_unit="lesson", rate_amount_minor=rate)

    @staticmethod
    def detail(response: httpx.Response) -> ResourcesResponse:
        assert response.status_code == 200, response.text
        return ResourcesResponse.model_validate(response.json())


def assignment(
    kind: str,
    resource: dict[str, object],
    status: str = "confirmed",
    override: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "kind": kind,
        "resource_id": record_id(resource),
        "status": status,
        "rate_override": override,
    }


@pytest.fixture
def allocator(client: TestClient, owner: SessionResponse) -> Allocator:
    return Allocator(client, owner)


def test_seventh_student_needs_second_court_and_coach_with_manual_confirmation(
    allocator: Allocator,
) -> None:
    source = allocator.planner.source(with_venue=True)
    for index in range(4):
        allocator.catalog.create(
            "students", name=f"Extra {index}", recurring_slot_ids=[record_id(source.slot)]
        )
    court = allocator.court(source)
    coach = allocator.coach()
    second_court = allocator.court(source, "Court B", 3000)
    second_coach = allocator.coach("Coach B", None)
    plan = allocator.planner.generate("2026-12")
    detail = allocator.save(
        allocator.read(plan.lessons[0].id),
        assignments=[
            assignment("court", court),
            assignment("coach", coach),
        ],
    )
    assert all(item.required == 1 and item.shortfall == 0 for item in detail.capacity)
    allocator.catalog.create(
        "students", name="Seventh", recurring_slot_ids=[record_id(source.slot)]
    )
    allocator.planner.generate(plan.month, allocator.planner.read(plan.month).version)
    detail = allocator.read(detail.lesson.id)
    assert detail.lesson.participant_count == 7
    assert all(item.required == 2 and item.shortfall == 1 for item in detail.capacity)
    detail = allocator.save(
        detail,
        assignments=[
            assignment("court", court),
            assignment("coach", coach),
            assignment("court", second_court, "proposed"),
            assignment("coach", second_coach, "proposed"),
        ],
    )
    assert all(item.shortfall == 1 and item.planned_shortfall == 0 for item in detail.capacity)
    assert detail.costs.confirmed.total_amount_minor == 10000
    assert detail.costs.proposed.known_amount_minor == 3000
    assert detail.costs.total.total_amount_minor is None
    detail = allocator.save(
        detail,
        assignments=[
            assignment("court", court),
            assignment("coach", coach),
            assignment("court", second_court),
            assignment("coach", second_coach, override={"amount_minor": 0, "unit": "lesson"}),
        ],
    )
    assert all(item.confirmed == 2 and item.shortfall == 0 for item in detail.capacity)
    assert detail.costs.total.total_amount_minor == 13000
    assert allocator.save(detail, assignments=[]).costs.total.total_amount_minor == 0


def test_capacity_overrides_restore_snapshotted_default_and_survive_rebuild(
    allocator: Allocator,
) -> None:
    source = allocator.planner.source()
    plan = allocator.planner.generate("2026-12")
    detail = allocator.save(allocator.read(plan.lessons[0].id), players_per_court_override=1)
    assert detail.players_per_court == 6 and detail.capacity[0].required == 2
    allocator.catalog.update(
        "class-types", source.class_type, players_per_court=3, players_per_coach=None
    )
    allocator.planner.generate(plan.month, allocator.planner.read(plan.month).version)
    detail = allocator.read(detail.lesson.id)
    assert detail.players_per_court == 3 and detail.capacity[0].players_per_resource == 1
    assert detail.capacity[1].required is None and detail.capacity[1].shortfall is None
    detail = allocator.save(detail, players_per_court_override=None)
    assert detail.capacity[0].players_per_resource == 3 and detail.capacity[0].required == 1


@pytest.mark.parametrize(
    "other_start, expected", [("18:00", False), ("18:30", True), ("19:00", True), ("20:00", False)]
)
@pytest.mark.parametrize("status", ["confirmed", "proposed"])
@pytest.mark.parametrize("kind", ["court", "coach"])
def test_conflict_boundaries_and_suggestions(
    allocator: Allocator, other_start: str, expected: bool, status: str, kind: str
) -> None:
    source = allocator.planner.source(with_venue=True)
    other = allocator.planner.source(start=other_start)
    resource = allocator.coach() if kind == "coach" else allocator.court(source)
    plan = allocator.planner.generate("2026-12")
    lesson = next(row for row in plan.lessons if row.recurring_slot_id == record_id(source.slot))
    other_lesson = next(
        row for row in plan.lessons if row.recurring_slot_id == record_id(other.slot)
    )
    allocator.save(
        allocator.read(other_lesson.id), assignments=[assignment(kind, resource, status)]
    )
    detail = allocator.read(lesson.id)
    candidate = next(row for row in detail.candidates if row.resource_id == record_id(resource))
    assert bool(candidate.conflicts) == expected
    assert candidate.suggested != expected
    saved = allocator.save(detail, assignments=[assignment(kind, resource)])
    assert bool(saved.assignments[0].conflicts) == expected
    if expected:
        assert saved.assignments[0].conflicts[0].status == status


def test_closure_and_source_removal_release_resources_and_require_reconfirmation(
    allocator: Allocator,
) -> None:
    source = allocator.planner.source()
    other = allocator.planner.source()
    coach = allocator.coach()
    plan = allocator.planner.generate("2026-12")
    first = next(row for row in plan.lessons if row.recurring_slot_id == record_id(source.slot))
    second = next(row for row in plan.lessons if row.recurring_slot_id == record_id(other.slot))
    allocator.save(allocator.read(first.id), assignments=[assignment("coach", coach)])
    plan = allocator.planner.close(
        allocator.planner.read(plan.month),
        "2026-12-07",
        "2026-12-07",
        slot_id=record_id(source.slot),
    )
    assert allocator.client.get(f"/api/v1/lessons/{first.id}/resources").status_code == 409
    assert allocator.read(second.id).candidates[0].suggested
    plan = allocator.planner.close(
        plan, "2026-12-07", "2026-12-07", closed=False, slot_id=record_id(source.slot)
    )
    assert allocator.read(first.id).assignments[0].status == AssignmentStatus.PROPOSED
    allocator.save(allocator.read(first.id), assignments=[assignment("coach", coach)])
    for student in source.students:
        allocator.catalog.update("students", student, recurring_slot_ids=[])
    source.slot = allocator.catalog.update("recurring-slots", source.slot, is_active=False)
    plan = allocator.planner.generate(plan.month, allocator.planner.read(plan.month).version)
    assert allocator.read(second.id).candidates[0].suggested
    source.slot = allocator.catalog.update("recurring-slots", source.slot, is_active=True)
    allocator.planner.generate(plan.month, plan.version)
    assert allocator.read(first.id).assignments[0].status == AssignmentStatus.PROPOSED


@pytest.mark.parametrize("change", ["time", "venue"])
def test_rebuild_preserves_rates_but_changed_context_requires_reconfirmation(
    allocator: Allocator, change: str
) -> None:
    source = allocator.planner.source(with_venue=True)
    court = allocator.court(source)
    plan = allocator.planner.generate("2026-12")
    detail = allocator.save(
        allocator.read(plan.lessons[0].id), assignments=[assignment("court", court)]
    )
    allocator.catalog.update("courts", court, name="Renamed court", hourly_rate_minor=9999)
    plan = allocator.planner.generate(plan.month, allocator.planner.read(plan.month).version)
    detail = allocator.read(detail.lesson.id)
    assert detail.assignments[0].status == AssignmentStatus.CONFIRMED
    assert detail.assignments[0].name == "Court A" and detail.costs.total.total_amount_minor == 4000
    new_venue = allocator.catalog.create("venues", name="Changed hall")
    change_fields: dict[str, object] = (
        {"start_time": "20:00"} if change == "time" else {"venue_id": record_id(new_venue)}
    )
    allocator.catalog.update("recurring-slots", source.slot, **change_fields)
    allocator.planner.generate(plan.month, plan.version)
    changed = allocator.read(detail.lesson.id)
    assert changed.assignments[0].status == AssignmentStatus.PROPOSED
    assert changed.assignments[0].venue_matches == (change == "time")
    assert changed.assignments[0].rate_amount_minor == 4000
    assert allocator.request(detail).status_code == 409


def test_rates_unknown_zero_override_reset_and_per_assignment_rounding(
    allocator: Allocator,
) -> None:
    source = allocator.planner.source(with_venue=True, duration=30)
    court = allocator.court(source, rate=1)
    coach = allocator.coach(rate=None)
    plan = allocator.planner.generate("2026-12")
    detail = allocator.save(
        allocator.read(plan.lessons[0].id),
        assignments=[assignment("court", court), assignment("coach", coach)],
    )
    assert detail.costs.total.known_amount_minor == 1 and detail.costs.total.unknown_count == 1
    detail = allocator.save(
        detail,
        assignments=[
            assignment("court", court, override={"amount_minor": 3, "unit": "hour"}),
            assignment("coach", coach, override={"amount_minor": 0, "unit": "lesson"}),
        ],
    )
    assert detail.costs.total.total_amount_minor == 2
    detail = allocator.save(
        detail, assignments=[assignment("court", court), assignment("coach", coach)]
    )
    assert (
        detail.costs.total.total_amount_minor is None and detail.costs.total.known_amount_minor == 1
    )
    detail = allocator.save(
        detail,
        assignments=[assignment("court", court, override={"amount_minor": None, "unit": "hour"})],
    )
    assert detail.costs.total.unknown_count == 1 and detail.costs.total.known_amount_minor == 0


def test_resource_and_draft_versions_protect_against_stale_concurrent_edits(
    allocator: Allocator,
) -> None:
    allocator.planner.source()
    plan = allocator.planner.generate("2026-12")
    detail = allocator.read(plan.lessons[0].id)
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda _: allocator.request(detail, players_per_coach_override=4), range(2)
            )
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert (
        allocator.planner.request(plan.month, "generate", {"version": plan.version}).status_code
        == 409
    )
    detail = allocator.read(detail.lesson.id)
    plan = allocator.planner.exclude_first(allocator.planner.read(plan.month))
    assert allocator.request(detail).status_code == 409
    plan = allocator.planner.plan(
        allocator.planner.request(plan.month, "confirm", {"version": plan.version})
    )
    saved = allocator.save(allocator.read(detail.lesson.id), players_per_court_override=5)
    assert saved.lesson.plan_status.value == "confirmed"
    assert allocator.planner.read(plan.month).status == plan.status


def test_invalid_reference_and_unsafe_estimates_rollback_every_change(allocator: Allocator) -> None:
    allocator.planner.source(duration=120)
    coach = allocator.coach(rate=1)
    plan = allocator.planner.generate("2026-12")
    original = allocator.read(plan.lessons[0].id)
    response = allocator.request(
        original,
        players_per_court_override=2,
        assignments=[
            assignment("coach", coach),
            {
                "kind": "coach",
                "resource_id": "missing",
                "status": "confirmed",
                "rate_override": None,
            },
        ],
    )
    assert response.status_code == 404
    assert allocator.read(original.lesson.id) == original
    response = allocator.request(
        original,
        assignments=[
            assignment("coach", coach, override={"amount_minor": 9007199254740991, "unit": "hour"})
        ],
    )
    assert response.status_code == 422
    assert allocator.read(original.lesson.id) == original


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "6", 9007199254740992])
def test_capacity_requires_positive_safe_integer(allocator: Allocator, bad: object) -> None:
    allocator.planner.source()
    plan = allocator.planner.generate("2026-12")
    assert (
        allocator.request(
            allocator.read(plan.lessons[0].id), players_per_court_override=bad
        ).status_code
        == 422
    )


def test_duplicates_missing_fields_and_unsupported_status_are_rejected(
    allocator: Allocator,
) -> None:
    allocator.planner.source()
    coach = allocator.coach()
    detail = allocator.read(allocator.planner.generate("2026-12").lessons[0].id)
    assert (
        allocator.request(detail, assignments=[assignment("coach", coach)] * 2).status_code == 422
    )
    assert (
        allocator.request(detail, assignments=[assignment("coach", coach, "reserved")]).status_code
        == 422
    )
    response = allocator.client.put(
        f"/api/v1/lessons/{detail.lesson.id}/resources",
        json={"version": detail.version},
        headers=allocator.catalog.headers,
    )
    assert response.status_code == 422


def test_inactive_or_wrong_venue_resources_are_not_newly_assignable(allocator: Allocator) -> None:
    source = allocator.planner.source(with_venue=True)
    other = allocator.planner.source(with_venue=True)
    court = allocator.court(other)
    coach = allocator.coach()
    allocator.planner.generate("2026-12")
    lesson = next(
        row
        for row in allocator.planner.read("2026-12").lessons
        if row.recurring_slot_id == record_id(source.slot)
    )
    detail = allocator.read(lesson.id)
    assert not any(row.resource_id == record_id(court) for row in detail.candidates)
    assert allocator.request(detail, assignments=[assignment("court", court)]).status_code == 409
    detail = allocator.save(detail, assignments=[assignment("coach", coach)])
    allocator.catalog.update("coaches", coach, is_active=False)
    detail = allocator.read(detail.lesson.id)
    assert not detail.assignments[0].is_active
    assert allocator.request(detail).status_code == 409
    saved = allocator.save(detail, assignments=[assignment("coach", coach, "proposed")])
    assert saved.assignments[0].status == AssignmentStatus.PROPOSED


def test_business_isolation_permissions_csrf_and_legacy_lessons(
    allocator: Allocator, application: FastAPI, owner: SessionResponse
) -> None:
    allocator.planner.source()
    coach = allocator.coach()
    detail = allocator.read(allocator.planner.generate("2026-12").lessons[0].id)
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other academy", timezone="UTC"))
        session.flush()
        session.add(
            CoachRecord(
                id=record_id(coach), business_id="other", name="Private coach", rate_unit="hour"
            )
        )
        session.add(
            LessonRecord(
                id="private",
                business_id="other",
                title="Private lesson",
                starts_at=detail.lesson.starts_at,
                ends_at=detail.lesson.ends_at,
                participant_count=1,
            )
        )
        session.add(
            LessonRecord(
                id="legacy",
                business_id=owner.user.business_id,
                title="Legacy lesson",
                starts_at=datetime(2026, 12, 8, tzinfo=UTC),
                ends_at=datetime(2026, 12, 8, 1, tzinfo=UTC),
                participant_count=6,
            )
        )
        session.flush()
        session.add(
            LessonResourceRecord(
                id="private-assignment",
                business_id="other",
                lesson_id="private",
                coach_id=record_id(coach),
                name="Private coach",
                status="confirmed",
                rate_unit="hour",
            )
        )
    saved = allocator.save(detail, assignments=[assignment("coach", coach)])
    assert saved.assignments[0].conflicts == []
    assert allocator.client.get("/api/v1/lessons/private/resources").status_code == 404
    items = allocator.client.get("/api/v1/lesson-resources?month=2026-12").json()["items"]
    assert "private" not in [item["id"] for item in items] and "legacy" in [
        item["id"] for item in items
    ]
    assert all(row.required is None for row in allocator.read("legacy").capacity)
    assert (
        allocator.client.put(f"/api/v1/lessons/{detail.lesson.id}/resources", json={}).status_code
        == 403
    )
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.role = "coach"
    assert allocator.client.get("/api/v1/lesson-resources?month=2026-12").status_code == 403
    assert allocator.client.get(f"/api/v1/lessons/{detail.lesson.id}/resources").status_code == 403
    assert allocator.request(saved).status_code == 403


def test_resource_snapshots_survive_restart(allocator: Allocator, settings: Settings) -> None:
    source = allocator.planner.source(with_venue=True)
    court = allocator.court(source)
    detail = allocator.read(allocator.planner.generate("2026-12").lessons[0].id)
    saved = allocator.save(
        detail,
        assignments=[assignment("court", court, "proposed", {"amount_minor": 0, "unit": "hour"})],
        players_per_coach_override=3,
    )
    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1") as restarted:
        restarted.cookies.update(allocator.client.cookies)
        assert (
            Allocator.detail(restarted.get(f"/api/v1/lessons/{detail.lesson.id}/resources"))
            == saved
        )


def test_exact_cost_arithmetic_does_not_use_floating_point() -> None:
    assert (
        ResourceCost.estimate(9007199254740991, RateUnit.HOUR, timedelta(minutes=30))
        == 4503599627370496
    )
    assert ResourceCost.estimate(None, RateUnit.HOUR, timedelta(hours=1)) is None
    with pytest.raises(PlanningValidationError):
        ResourceCost.estimate(9007199254740991, RateUnit.HOUR, timedelta(hours=2))


def test_rebuild_rejects_duration_that_would_make_resource_estimates_unreadable(
    allocator: Allocator,
) -> None:
    source = allocator.planner.source()
    coach = allocator.coach()
    plan = allocator.planner.generate("2026-12")
    detail = allocator.save(
        allocator.read(plan.lessons[0].id),
        assignments=[
            assignment("coach", coach, override={"amount_minor": 9007199254740991, "unit": "hour"})
        ],
    )
    allocator.catalog.update("recurring-slots", source.slot, duration_minutes=120)
    current = allocator.planner.read(plan.month)
    response = allocator.planner.request(plan.month, "generate", {"version": current.version})
    assert response.status_code == 422
    assert allocator.read(detail.lesson.id) == detail
    assert allocator.planner.read(plan.month) == current


def test_resource_save_and_draft_rebuild_cannot_both_use_old_state(allocator: Allocator) -> None:
    allocator.planner.source()
    plan = allocator.planner.generate("2026-12")
    detail = allocator.read(plan.lessons[0].id)
    with ThreadPoolExecutor(max_workers=2) as executor:
        resource_save = executor.submit(allocator.request, detail, players_per_court_override=3)
        rebuild = executor.submit(
            allocator.planner.request, plan.month, "generate", {"version": plan.version}
        )
        statuses = [resource_save.result().status_code, rebuild.result().status_code]
    assert sorted(statuses) == [200, 409]
