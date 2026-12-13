from datetime import timedelta
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import ReconciliationEventRecord
from tests.test_billing import Biller

MONTH = "2080-01"


@pytest.fixture
def biller(client: TestClient, owner: SessionResponse) -> Biller:
    return Biller(client, owner)


def change(
    biller: Biller, lesson_id: str, request: dict[str, object], *, apply: bool = False
) -> httpx.Response:
    action = "change" if apply else "change-preview"
    result: httpx.Response = biller.client.post(
        f"/api/v1/lessons/{lesson_id}/{action}", json=request, headers=biller.catalog.headers
    )
    return result


def test_paid_and_unpaid_cancellation_is_atomic_repeatable_and_credit_stays_usable(
    biller: Biller, application: FastAPI
) -> None:
    source = biller.planner.source(fee=6400)
    plan = biller.attendance.confirm(biller.planner.generate(MONTH))
    lesson = plan.lessons[0]
    billed = biller.detail(biller.generate(MONTH))
    original = biller.attendance.read(lesson.id)
    request: dict[str, object] = {"new_date": None, "excluded_participant_ids": []}
    preview = change(biller, lesson.id, request)
    assert preview.status_code == 200
    assert not preview.json()["blockers"]
    assert biller.attendance.read(lesson.id) == original
    first = billed.bills[0]
    paid = biller.bill(biller.pay(first, "pay-all"))
    stale = change(biller, lesson.id, {**request, "token": preview.json()["token"]}, apply=True)
    assert stale.status_code == 409
    preview = change(biller, lesson.id, request)
    assert any("carries" in row["outcome"] for row in preview.json()["students"])
    assert any("waived" in row["outcome"] for row in preview.json()["students"])
    body = {**request, "token": preview.json()["token"]}
    saved = change(biller, lesson.id, body, apply=True)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"lesson_id": None, "local_date": lesson.local_date.isoformat()}
    assert change(biller, lesson.id, body, apply=True).json() == saved.json()
    calendar = biller.client.get(f"/api/v1/calendar?month={MONTH}").json()
    assert lesson.id not in {item["id"] for item in calendar["lessons"]}
    final_bills = biller.read(MONTH).bills
    assert next(row for row in final_bills if row.id == first.id).receipts == paid.receipts
    assert sum(charge.waived_minor for row in final_bills for charge in row.charges) == 6400
    carryovers = biller.read("2080-02").carryovers
    assert len(carryovers) == 1 and carryovers[0].amount_minor == 6400
    # The approval was recorded before the host clock was corrected backwards.
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        approval = session.scalars(
            select(ReconciliationEventRecord).where(
                ReconciliationEventRecord.entitlement_id == carryovers[0].id
            )
        ).one()
        approval.created_at += timedelta(days=1)
    destination_plan = biller.attendance.confirm(biller.planner.generate("2080-02"))
    later_bills = biller.detail(biller.generate("2080-02")).bills
    later = next(row for row in later_bills if row.student_id == first.student_id)
    assert later.credited_minor == 6400
    assert [row.id for row in later.applied_carryovers] == [carryovers[0].id]
    assert biller.attendance.read(destination_plan.lessons[0].id).lesson.participant_count == 2
    path = f"/api/v1/reconciliation/{carryovers[0].id}"
    restored = biller.client.post(
        f"{path}/reverse",
        headers=biller.catalog.headers,
        json={"version": later.applied_carryovers[0].version},
    )
    assert restored.status_code == 200 and restored.json()["status"] == "available"
    prepared = biller.detail(biller.generate("2080-02"))
    assert all(row.credited_minor == 0 and not row.applied_carryovers for row in prepared.bills)
    assert len(prepared.carryovers) == 1 and not prepared.carryovers[0].apply_on_prepare
    assert [event["action"] for event in restored.json()["events"]] == [
        "approved_paid",
        "credit_applied",
        "reversed",
    ]
    target = biller.planner.request(
        "2080-02",
        "lessons",
        {
            "request_id": str(uuid4()),
            "local_date": "2080-02-05",
            "title": "Makeup",
            "start_time": "10:00",
            "duration_minutes": 60,
            "class_type_id": source.class_type["id"],
            "venue_id": None,
            "student_ids": [],
        },
    )
    assert target.status_code == 201
    target_id = target.json()["id"]
    makeup = biller.client.post(
        f"{path}/makeup",
        headers=biller.catalog.headers,
        json={
            "version": restored.json()["version"],
            "target_lesson_id": target_id,
            "target_version": biller.attendance.read(target_id).version,
        },
    )
    assert makeup.status_code == 200, makeup.text
    assert biller.attendance.read(target_id).lesson.participant_count == 1
    assert not biller.read("2080-02").carryovers


def test_cross_month_reschedule_prevents_cancelled_debt_and_keeps_moved_fee_once(
    biller: Biller,
) -> None:
    biller.planner.source(fee=3500)
    plan = biller.attendance.confirm(biller.planner.generate(MONTH))
    lesson = plan.lessons[0]
    original = biller.attendance.read(lesson.id)
    excluded, attending = original.participants
    request: dict[str, object] = {
        "new_date": "2080-02-02",
        "excluded_participant_ids": [excluded.id],
    }
    preview = change(biller, lesson.id, request)
    assert preview.status_code == 200 and not preview.json()["blockers"]
    body = {**request, "token": preview.json()["token"]}
    saved = change(biller, lesson.id, body, apply=True)
    assert saved.status_code == 200, saved.text
    target = saved.json()["lesson_id"]
    roster = biller.attendance.read(target)
    assert [(row.student_id, row.root_participant_id) for row in roster.participants] == [
        (attending.student_id, attending.id)
    ]
    assert roster.lesson.participant_count == 1
    assert biller.client.get(f"/api/v1/lessons/{target}/resources").json()["assignments"] == []
    assert change(biller, lesson.id, body, apply=True).json() == saved.json()
    charged = biller.detail(biller.generate(MONTH))
    assert [row.student_id for row in charged.bookings if row.lesson_id == lesson.id] == [
        attending.student_id
    ]
    assert biller.detail(biller.generate("2080-02")).bills == []
    report = biller.client.get("/api/v1/calendar?month=2080-02").json()
    assert next(row for row in report["lessons"] if row["id"] == target)["participant_count"] == 1


def test_preview_blocks_partial_payments_and_overlapping_students_without_mutation(
    biller: Biller,
) -> None:
    biller.planner.source(fee=6400)
    plan = biller.attendance.confirm(biller.planner.generate(MONTH))
    lesson = plan.lessons[0]
    original = biller.attendance.read(lesson.id)
    bill = biller.detail(biller.generate(MONTH)).bills[0]
    biller.bill(biller.pay(bill, "partly", amount_minor=3200))
    request: dict[str, object] = {"new_date": None}
    preview = change(biller, lesson.id, request)
    assert preview.status_code == 200 and "partial" in preview.json()["blockers"][0]
    assert (
        change(
            biller, lesson.id, {**request, "token": preview.json()["token"]}, apply=True
        ).status_code
        == 409
    )
    assert biller.attendance.read(lesson.id) == original
    collision = change(
        biller, lesson.id, {"new_date": (lesson.local_date + timedelta(days=7)).isoformat()}
    )
    assert collision.status_code == 200 and collision.json()["blockers"]


def test_unconfirmed_reschedule_is_not_billed_and_cancel_before_billing_creates_no_debt(
    biller: Biller,
) -> None:
    biller.planner.source(fee=6500)
    draft = biller.planner.generate(MONTH)
    plan = biller.planner.plan(biller.planner.request(MONTH, "confirm", {"version": draft.version}))
    lesson = plan.lessons[0]
    preview = change(biller, lesson.id, {"new_date": "2080-02-02"}).json()
    assert len(preview["blockers"]) == 2 and "Monthly Planning" in preview["blockers"][0]
    cancel = change(biller, lesson.id, {"new_date": None}).json()
    assert not cancel["blockers"]
    assert (
        change(
            biller, lesson.id, {"new_date": None, "token": cancel["token"]}, apply=True
        ).status_code
        == 200
    )
    assert not [
        row for row in biller.detail(biller.generate(MONTH)).bookings if row.lesson_id == lesson.id
    ]


def test_private_lessons_with_the_same_title_and_venue_can_run_in_parallel(biller: Biller) -> None:
    source = biller.planner.source(fee=6500, with_venue=True)
    assert source.venue is not None
    ids: list[str] = []
    for day, student in zip(("2080-01-02", "2080-01-03"), source.students, strict=True):
        lesson = biller.planner.request(
            MONTH,
            "lessons",
            {
                "request_id": str(uuid4()),
                "local_date": day,
                "title": "Private lesson",
                "start_time": "10:00",
                "duration_minutes": 60,
                "class_type_id": source.class_type["id"],
                "venue_id": source.venue["id"],
                "student_ids": [student["id"]],
            },
        )
        assert lesson.status_code == 201, lesson.text
        ids.append(lesson.json()["id"])
    request: dict[str, object] = {"new_date": "2080-01-03"}
    preview = change(biller, ids[0], request)
    assert preview.json()["blockers"] == []
    saved = change(biller, ids[0], {**request, "token": preview.json()["token"]}, apply=True)
    assert saved.status_code == 200, saved.text
    assert saved.json()["lesson_id"] != ids[1]
    assert biller.attendance.read(ids[1]).participants[0].student_id == source.students[1]["id"]


def test_rescheduled_class_keeps_its_original_slot_for_overlap_checks(biller: Biller) -> None:
    biller.planner.source(fee=6500)
    draft = biller.planner.generate(MONTH)
    original, other = draft.lessons[:2]
    draft = biller.planner.plan(
        biller.planner.request(
            MONTH,
            "selections",
            {
                "version": draft.version,
                "selections": [
                    {"lesson_id": other.id, "student_id": row.student_id, "included": False}
                    for row in other.participants
                ],
            },
        )
    )
    biller.attendance.confirm(draft)
    request: dict[str, object] = {"new_date": (original.local_date + timedelta(days=1)).isoformat()}
    preview = change(biller, original.id, request).json()
    moved = change(biller, original.id, {**request, "token": preview["token"]}, apply=True)
    assert moved.status_code == 200, moved.text
    overlap = change(biller, moved.json()["lesson_id"], {"new_date": other.local_date.isoformat()})
    assert overlap.json()["blockers"] == ["This class already runs at that time."]


def test_cancelling_source_of_unbilled_voluntary_move_preserves_late_reply_route(
    biller: Biller,
) -> None:
    source = biller.planner.source(fee=6500)
    draft = biller.planner.generate(MONTH)
    plan = biller.planner.plan(biller.planner.request(MONTH, "confirm", {"version": draft.version}))
    lesson = plan.lessons[0]
    attending = biller.attendance.read(lesson.id)
    target = biller.planner.request(
        MONTH,
        "lessons",
        {
            "request_id": str(uuid4()),
            "local_date": "2080-01-31",
            "title": "Optional class",
            "start_time": "09:00",
            "duration_minutes": 60,
            "class_type_id": source.class_type["id"],
            "venue_id": None,
            "student_ids": [],
        },
    )
    assert target.status_code == 201
    assert (
        biller.attendance.move(attending, biller.attendance.read(target.json()["id"])).status_code
        == 200
    )
    request: dict[str, object] = {"new_date": None}
    blocked = change(biller, lesson.id, request).json()
    assert len(blocked["blockers"]) == 1 and "Monthly Planning" in blocked["blockers"][0]
    assert (
        change(biller, lesson.id, {**request, "token": blocked["token"]}, apply=True).status_code
        == 409
    )
    reply = biller.planner.request(
        MONTH,
        "replies",
        {
            "version": biller.planner.read(MONTH).version,
            "student_id": attending.participants[0].student_id,
            "recurring_slot_id": source.slot["id"],
            "confirmed": True,
        },
    )
    assert reply.status_code == 200
    allowed = change(biller, lesson.id, request).json()
    assert not allowed["blockers"]
    assert (
        change(biller, lesson.id, {**request, "token": allowed["token"]}, apply=True).status_code
        == 200
    )
    billed = biller.detail(biller.generate(MONTH))
    assert [
        charge.participant_id
        for bill in billed.bills
        for charge in bill.charges
        if charge.lesson_id == lesson.id
    ] == [attending.participants[0].id]
