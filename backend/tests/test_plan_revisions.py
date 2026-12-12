from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.planning.schemas import MonthlyPlanResponse
from tests.test_attendance import AttendanceClient
from tests.test_billing import Biller
from tests.test_lesson_changes import change
from tests.test_lesson_resources import Allocator, assignment
from tests.test_management import record_id
from tests.test_monthly_planning import Planner

MONTH = "2027-01"


@pytest.fixture
def allocator(client: TestClient, owner: SessionResponse) -> Allocator:
    return Allocator(client, owner)


def change_plan(planner: Planner, plan: MonthlyPlanResponse, action: str) -> MonthlyPlanResponse:
    return planner.plan(planner.request(plan.month, action, {"version": plan.version}))


def courts(
    planner: Planner, plan: MonthlyPlanResponse, lesson_id: str, ids: list[str]
) -> MonthlyPlanResponse:
    return planner.plan(
        planner.client.put(
            f"/api/v1/monthly-plans/{plan.month}/lessons/{lesson_id}/courts",
            headers=planner.catalog.headers,
            json={"version": plan.version, "court_ids": ids},
        )
    )


def test_reopened_plan_isolated_until_reconfirmed_and_discardable(allocator: Allocator) -> None:
    planner = allocator.planner
    source = planner.source(with_venue=True)
    court = allocator.court(source, "Court 17")
    other = allocator.court(source, "Court 18")
    draft = planner.generate(MONTH)
    first, second = draft.lessons[:2]
    ready = courts(planner, draft, first.id, [record_id(court)])
    published = change_plan(planner, ready, "confirm")
    assert not published.is_revision
    initial = planner.client.get(f"/api/v1/calendar?month={MONTH}").json()["lessons"]

    rev = change_plan(planner, published, "reopen")
    assert rev.is_revision and rev.status == "draft"
    assert planner.generate(MONTH) == rev
    assert planner.request(MONTH, "generate", {"version": rev.version}).status_code == 409
    assert planner.request(MONTH, "confirm", {"version": published.version}).status_code == 409
    edited = planner.exclude_first(rev)
    assert edited.lessons[0].participant_count == 1
    edited = courts(planner, edited, first.id, [record_id(other)])
    day = second.local_date.isoformat()
    edited = planner.close(edited, day, day, slot_id=record_id(source.slot))
    assert planner.read(MONTH) == edited
    assert planner.client.get(f"/api/v1/calendar?month={MONTH}").json()["lessons"] == initial
    discarded = change_plan(planner, edited, "discard-revision")
    assert discarded.lessons == published.lessons and not discarded.is_revision

    rev = change_plan(planner, discarded, "reopen")
    rev = planner.exclude_first(rev)
    rev = courts(planner, rev, first.id, [record_id(other)])
    rev = planner.close(rev, day, day, slot_id=record_id(source.slot))
    reply = {
        "version": rev.version,
        "recurring_slot_id": record_id(source.slot),
        "student_id": record_id(source.students[1]),
        "confirmed": True,
    }
    rev = planner.plan(planner.request(MONTH, "replies", reply))
    saved = change_plan(planner, rev, "confirm")
    assert saved.status == "confirmed" and not saved.is_revision
    assert [row.id for row in saved.lessons] == [row.id for row in published.lessons]
    assert saved.lessons[0].participants[0].id == first.participants[0].id
    assert saved.lessons[0].participant_count == 1
    assert saved.lessons[0].court_ids == [record_id(other)]
    assert saved.lessons[1].is_closed
    assert all(row.participants[1].reply_confirmed for row in saved.lessons)
    assert not any(row.participants[0].reply_confirmed for row in saved.lessons)
    assert second.id not in {
        row["id"] for row in planner.client.get(f"/api/v1/calendar?month={MONTH}").json()["lessons"]
    }


def test_new_court_number_in_revision_does_not_change_a_published_booking(
    allocator: Allocator,
) -> None:
    planner = allocator.planner
    planner.source(with_venue=True)
    published = change_plan(planner, planner.generate(MONTH), "confirm")
    lesson_id = published.lessons[0].id
    for final_action in ("discard-revision", "confirm"):
        rev = change_plan(planner, published, "reopen")
        edited = planner.plan(
            planner.client.put(
                f"/api/v1/monthly-plans/{MONTH}/lessons/{lesson_id}/courts",
                headers=planner.catalog.headers,
                json={"version": rev.version, "court_ids": [], "new_court_numbers": [17]},
            )
        )
        assert len(edited.lessons[0].court_ids) == 1
        assert allocator.read(lesson_id).assignments == []
        published = change_plan(planner, edited, final_action)
    assert [row.name for row in allocator.read(lesson_id).assignments] == ["Court 17"]


def test_revision_checks_new_booking_history_without_partial_publication(
    allocator: Allocator,
) -> None:
    planner = allocator.planner
    source = planner.source(fee=1000)
    published = change_plan(planner, planner.generate(MONTH), "confirm")
    rev = change_plan(planner, published, "reopen")
    first, second = rev.lessons[:2]
    day = second.local_date.isoformat()
    edited = planner.close(rev, day, day, slot_id=record_id(source.slot))
    edited = planner.exclude_first(edited)
    roster = AttendanceClient(planner.catalog)
    assert roster.mark(roster.read(first.id), "present").status_code == 200
    latest = planner.read(MONTH)
    assert latest.is_revision and not latest.lessons[0].participants[0].selection_editable
    assert planner.request(MONTH, "confirm", {"version": latest.version}).status_code == 409
    assert planner.read(MONTH).is_revision
    assert roster.read(first.id).participants[0].attendance_status == "present"
    calendar = planner.client.get(f"/api/v1/calendar?month={MONTH}").json()
    assert any(row["id"] == second.id for row in calendar["lessons"])
    assert not planner.read(MONTH).lessons[0].closure_editable
    discarded = change_plan(planner, latest, "discard-revision")
    assert discarded.lessons[0].participant_count == 2


def test_live_court_conflict_can_be_resolved_without_disturbing_other_assignments(
    allocator: Allocator,
) -> None:
    planner = allocator.planner
    source = planner.source(with_venue=True)
    old = allocator.court(source, "Court 16")
    new = allocator.court(source, "Court 17")
    live = allocator.court(source, "Court 18")
    teacher = allocator.coach()
    draft = planner.generate(MONTH)
    lesson_id = draft.lessons[0].id
    allocator.save(allocator.read(lesson_id), assignments=[assignment("court", old)])
    published = change_plan(planner, planner.read(MONTH), "confirm")
    rev = change_plan(planner, published, "reopen")
    courts(planner, rev, lesson_id, [record_id(new)])
    allocator.save(
        allocator.read(lesson_id),
        assignments=[
            assignment("court", live),
            assignment("coach", teacher, override={"amount_minor": 5200, "unit": "lesson"}),
        ],
    )
    latest = planner.read(MONTH)
    assert planner.request(MONTH, "confirm", {"version": latest.version}).status_code == 409
    revised = courts(planner, latest, lesson_id, [record_id(new)])
    change_plan(planner, revised, "confirm")
    assignments = allocator.read(lesson_id).assignments
    assert {row.resource_id for row in assignments} == {record_id(new), record_id(teacher)}
    saved_coach = next(row for row in assignments if row.resource_id == record_id(teacher))
    assert saved_coach.rate_override and saved_coach.rate_override.amount_minor == 5200


def test_revision_reply_is_not_billable_until_reconfirmed(allocator: Allocator) -> None:
    planner = allocator.planner
    source = planner.source(fee=6500)
    published = change_plan(planner, planner.generate(MONTH), "confirm")
    rev = change_plan(planner, published, "reopen")
    rev = planner.plan(
        planner.request(
            MONTH,
            "replies",
            {
                "version": rev.version,
                "recurring_slot_id": record_id(source.slot),
                "student_id": record_id(source.students[0]),
                "confirmed": True,
            },
        )
    )
    bill_url = f"/api/v1/billing/{MONTH}/generate"
    body = {"include_court_costs": False}
    initial = planner.client.post(bill_url, json=body, headers=planner.catalog.headers)
    assert initial.status_code == 200 and initial.json()["bills"] == []
    change_plan(planner, planner.read(MONTH), "confirm")
    generated = planner.client.post(bill_url, json=body, headers=planner.catalog.headers)
    assert generated.status_code == 200
    bills = generated.json()["bills"]
    assert [(row["student_id"], row["balance_minor"]) for row in bills] == [
        (record_id(source.students[0]), len(rev.lessons) * 6500)
    ]
    rev = change_plan(planner, planner.read(MONTH), "reopen")
    first = rev.lessons[0]
    assert not first.closure_editable and not first.participants[0].selection_editable
    assert first.participants[1].selection_editable
    selection = {
        "student_id": first.participants[0].student_id,
        "lesson_id": first.id,
        "included": False,
    }
    assert (
        planner.request(
            MONTH, "selections", {"version": rev.version, "selections": [selection]}
        ).status_code
        == 409
    )
    change_plan(planner, rev, "discard-revision")
    assert planner.client.get("/api/v1/billing", params={"month": MONTH}).json()["bills"] == bills


@pytest.mark.parametrize("reschedule", [False, True], ids=["cancel", "reschedule"])
def test_revisions_cannot_resurrect_whole_class_changes(
    client: TestClient, owner: SessionResponse, reschedule: bool
) -> None:
    biller = Biller(client, owner)
    planner = biller.planner
    month = "2080-01"
    source = planner.source(fee=3500)
    published = biller.attendance.confirm(planner.generate(month))
    original = published.lessons[0]
    day = original.local_date.isoformat()
    rev = change_plan(planner, published, "reopen")
    planner.close(rev, day, day, slot_id=record_id(source.slot))
    new_date = (original.local_date + timedelta(days=1)).isoformat() if reschedule else None
    request: dict[str, object] = {"new_date": new_date}
    preview = change(biller, original.id, request)
    assert preview.status_code == 200, preview.text
    saved = change(biller, original.id, {**request, "token": preview.json()["token"]}, apply=True)
    assert saved.status_code == 200, saved.text
    visible = planner.client.get("/api/v1/calendar", params={"month": month}).json()["lessons"]
    assert original.id not in {item["id"] for item in visible}
    if reschedule:
        replacement = saved.json()["lesson_id"]
        assert replacement in {item["id"] for item in visible}
        assert replacement not in {lesson.id for lesson in planner.read(month).lessons}

    latest = planner.read(month)
    assert planner.request(month, "confirm", {"version": latest.version}).status_code == 409
    discarded = change_plan(planner, latest, "discard-revision")
    rev = change_plan(planner, discarded, "reopen")
    archived = next(row for row in rev.lessons if row.id == original.id)
    assert archived.is_closed and not archived.closure_editable
    undo = {
        "version": rev.version,
        "start_date": day,
        "end_date": day,
        "recurring_slot_id": record_id(source.slot),
        "closed": False,
    }
    assert planner.request(month, "closures", undo).status_code == 409
    assert planner.request(month, "generate", {"version": rev.version}).status_code == 409
    change_plan(planner, rev, "confirm")
    assert (
        planner.client.get("/api/v1/calendar", params={"month": month}).json()["lessons"] == visible
    )


@pytest.mark.parametrize("operation", ["late trial", "payment"])
def test_new_live_booking_history_blocks_applying_a_pending_skip(
    client: TestClient, owner: SessionResponse, operation: str
) -> None:
    biller = Biller(client, owner)
    planner = biller.planner
    source = planner.source(fee=3500)
    published = biller.attendance.confirm(planner.generate(MONTH))
    original = published.lessons[0]
    day = original.local_date.isoformat()
    rev = change_plan(planner, published, "reopen")
    planner.close(rev, day, day, slot_id=record_id(source.slot))
    if operation == "late trial":
        trial = biller.catalog.create("students", name="Late joiner")
        added = biller.attendance.add(
            biller.attendance.read(original.id),
            record_id(trial),
            kind="trial",
            fee_amount_minor=1200,
        )
        assert added.status_code == 201, added.text
    else:
        bill = biller.detail(biller.generate(MONTH)).bills[0]
        paid = biller.bill(biller.pay(bill, "paid-during-revision"))
        assert paid.balance_minor == 0
    before_bills = biller.read(MONTH).bills
    before_roster = biller.attendance.read(original.id)
    latest = planner.read(MONTH)
    assert planner.request(MONTH, "confirm", {"version": latest.version}).status_code == 409
    change_plan(planner, latest, "discard-revision")
    assert biller.read(MONTH).bills == before_bills
    assert biller.attendance.read(original.id) == before_roster
