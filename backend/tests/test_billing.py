from concurrent.futures import ThreadPoolExecutor
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.billing.domain import ChargePricing
from shuttle_scholar.billing.schemas import BillingResponse, BillResponse, BookingBilling
from shuttle_scholar.config import Settings
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ChargeRecord,
    UserRecord,
)
from tests.support import restart_client
from tests.test_attendance import AttendanceClient
from tests.test_lesson_resources import Allocator, assignment
from tests.test_management import CatalogClient, record_id


class Biller:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.client = client
        self.catalog = CatalogClient(client, owner)
        self.attendance = AttendanceClient(self.catalog, confirm_replies=True)
        self.planner = self.attendance.planner

    def read(self, month: str = "2026-12") -> BillingResponse:
        return self.detail(self.client.get(f"/api/v1/billing?month={month}"))

    def generate(self, month: str = "2026-12", courts: bool = False) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/billing/{month}/generate",
            json={"include_court_costs": courts},
            headers=self.catalog.headers,
        )
        return response

    def override(self, booking: BookingBilling, **fields: object) -> httpx.Response:
        response: httpx.Response = self.client.put(
            f"/api/v1/participants/{booking.participant_id}/billing",
            json={
                "version": booking.version,
                "billing_frequency": booking.billing_frequency,
                **fields,
            },
            headers=self.catalog.headers,
        )
        return response

    def pay(self, bill: BillResponse, key: str, **fields: object) -> httpx.Response:
        operation = "receipts" if "amount_minor" in fields else "settle"
        response: httpx.Response = self.client.post(
            f"/api/v1/bills/{bill.id}/{operation}",
            json={"version": bill.version, "request_key": key, **fields},
            headers=self.catalog.headers,
        )
        return response

    @staticmethod
    def detail(response: httpx.Response) -> BillingResponse:
        assert response.status_code == 200, response.text
        return BillingResponse.model_validate(response.json())

    @staticmethod
    def bill(response: httpx.Response) -> BillResponse:
        assert response.status_code == 200, response.text
        return BillResponse.model_validate(response.json())


@pytest.fixture
def biller(client: TestClient, owner: SessionResponse) -> Biller:
    return Biller(client, owner)


@pytest.mark.parametrize("fee_scope", ["student", "lesson"])
def test_awaiting_students_do_not_generate_charges_until_they_reply(
    biller: Biller, fee_scope: str
) -> None:
    source = biller.planner.source(fee=6500)
    biller.catalog.update("class-types", source.class_type, fee_scope=fee_scope)
    month = "2026-12"
    plan = biller.planner.generate(month)
    plan = biller.planner.plan(biller.planner.request(month, "confirm", {"version": plan.version}))
    held = biller.detail(biller.generate(month))
    assert held.bookings and all(row.awaiting_reply for row in held.bookings)
    assert held.bills == []
    confirmed = record_id(source.students[0])
    reply = biller.client.put(
        f"/api/v1/monthly-plans/{month}/replies",
        headers=biller.catalog.headers,
        json={
            "version": plan.version,
            "recurring_slot_id": record_id(source.slot),
            "student_id": confirmed,
            "confirmed": True,
        },
    )
    assert reply.status_code == 200, reply.text
    result = biller.detail(biller.generate(month))
    assert all(
        row.awaiting_student_reply == (row.student_id != confirmed) for row in result.bookings
    )
    if fee_scope == "lesson":
        assert result.bills == [] and all(row.awaiting_reply for row in result.bookings)
    else:
        assert [bill.student_id for bill in result.bills] == [confirmed]
        assert all(row.awaiting_reply == row.awaiting_student_reply for row in result.bookings)


def test_four_snapshotted_lessons_total_260_and_generation_does_not_record_attendance(
    biller: Biller,
) -> None:
    source = biller.planner.source(fee=6500)
    plan = biller.attendance.confirm(biller.planner.generate("2026-12"))
    biller.catalog.update("class-types", source.class_type, fee_amount_minor=9900)
    before = biller.attendance.read(plan.lessons[0].id)
    first = biller.detail(biller.generate())
    assert len(first.bookings) == 8 and len(first.bills) == 2
    assert {bill.total_minor for bill in first.bills} == {26000}
    assert {bill.balance_minor for bill in first.bills} == {26000}
    assert all(charge.amount_minor == 6500 for bill in first.bills for charge in bill.charges)
    assert biller.detail(biller.generate()) == first
    assert biller.attendance.read(plan.lessons[0].id) == before
    settled = biller.bill(biller.pay(first.bills[0], "settle-a"))
    assert settled.received_minor == 26000 and settled.balance_minor == 0
    assert len(settled.receipts) == 1 and len(settled.receipts[0].allocations) == 4
    assert biller.bill(biller.pay(first.bills[0], "settle-a")) == settled
    assert biller.attendance.read(plan.lessons[0].id) == before


def test_drafts_exclusions_and_closed_dates_create_no_charges(biller: Biller) -> None:
    biller.planner.source(fee=6500)
    draft = biller.planner.generate("2026-12")
    assert biller.detail(biller.generate()).bills == []
    draft = biller.planner.exclude_first(draft)
    draft = biller.planner.close(draft, "2026-12-28", "2026-12-28")
    biller.attendance.confirm(draft)
    saved = biller.detail(biller.generate())
    assert len(saved.bookings) == 5
    assert sorted(bill.total_minor for bill in saved.bills) == [13000, 19500]


def test_after_lesson_preference_and_booking_override_settle_only_one_lesson(
    biller: Biller,
) -> None:
    source = biller.planner.source(fee=6500)
    biller.catalog.update("students", source.students[0], billing_frequency="after_lesson")
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    monthly = next(row for row in biller.read().bookings if row.billing_frequency == "monthly")
    overridden = biller.detail(biller.override(monthly, billing_frequency="after_lesson"))
    assert biller.override(monthly, billing_frequency="monthly").status_code == 409
    assert sum(row.billing_frequency == "after_lesson" for row in overridden.bookings) == 5
    saved = biller.detail(biller.generate())
    assert sorted(bill.total_minor for bill in saved.bills) == [6500] * 5 + [19500]
    per_lesson = next(row for row in saved.bills if row.billing_frequency == "after_lesson")
    paid = biller.bill(biller.pay(per_lesson, "one-lesson"))
    assert paid.balance_minor == 0 and len(paid.charges) == 1
    assert sum(row.received_minor for row in biller.read().bills) == 6500
    latest = next(row for row in saved.bookings if row.participant_id == monthly.participant_id)
    assert biller.override(latest, billing_frequency="monthly").status_code == 409


def test_partial_allocations_validate_balance_and_retries_are_not_duplicate_payments(
    biller: Biller,
) -> None:
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    saved = biller.detail(biller.generate())
    first, other = saved.bills
    allocation = {"charge_id": first.charges[-1].id, "amount_minor": 1000}
    partial = biller.bill(
        biller.pay(first, "partial", amount_minor=1000, note="Cash", allocations=[allocation])
    )
    assert partial.balance_minor == 25000 and partial.received_minor == 1000
    assert partial.charges[-1].balance_minor == 5500
    assert partial.receipts[0].allocations[0].charge_id == first.charges[-1].id
    assert (
        biller.bill(
            biller.pay(first, "partial", amount_minor=1000, note="Cash", allocations=[allocation])
        )
        == partial
    )
    assert biller.pay(first, "other-key", amount_minor=1000).status_code == 409
    assert biller.pay(partial, "partial", amount_minor=2000).status_code == 409
    assert biller.pay(other, "partial", amount_minor=1000).status_code == 409
    assert biller.pay(partial, "overpay", amount_minor=25001).status_code == 409
    assert (
        biller.pay(
            partial,
            "foreign",
            amount_minor=1000,
            allocations=[{"charge_id": other.charges[0].id, "amount_minor": 1000}],
        ).status_code
        == 409
    )
    assert (
        biller.pay(partial, "bad-sum", amount_minor=1001, allocations=[allocation]).status_code
        == 422
    )
    assert (
        biller.pay(
            partial, "bad-duplicate", amount_minor=2000, allocations=[allocation, allocation]
        ).status_code
        == 422
    )
    assert (
        biller.pay(
            partial,
            "too-much",
            amount_minor=6000,
            allocations=[{"charge_id": first.charges[-1].id, "amount_minor": 6000}],
        ).status_code
        == 409
    )
    assert biller.pay(partial, "zero", amount_minor=0).status_code == 422
    assert biller.pay(partial, "float", amount_minor=1.5).status_code == 422
    settled = biller.bill(biller.pay(partial, "rest"))
    assert settled.balance_minor == 0 and len(settled.receipts) == 2


def test_missing_fee_is_visible_and_explicit_zero_override_can_resolve_it(biller: Biller) -> None:
    biller.planner.source()
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    pending = biller.read()
    assert all(row.amount_minor is None and row.pricing_issue for row in pending.bookings)
    assert biller.generate().status_code == 409
    assert biller.read().bills == []
    for booking in pending.bookings:
        current = next(
            row for row in biller.read().bookings if row.participant_id == booking.participant_id
        )
        assert biller.override(current, fee_amount_minor=0).status_code == 200
    saved = biller.detail(biller.generate())
    assert all(bill.total_minor == 0 and bill.balance_minor == 0 for bill in saved.bills)
    assert biller.bill(biller.pay(saved.bills[0], "zero-settle")).receipts == []


def test_cross_month_move_keeps_one_original_charge_and_override_follows_chain(
    biller: Biller,
) -> None:
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    january = biller.planner.generate("2027-01")
    january = biller.attendance.confirm(biller.planner.exclude_first(january))
    source = biller.attendance.read(december.lessons[0].id)
    target = biller.attendance.read(january.lessons[0].id)
    assert biller.attendance.move(source, target).status_code == 200
    root = next(
        row for row in biller.read().bookings if row.participant_id == source.participants[0].id
    )
    assert (
        biller.override(root, billing_frequency="after_lesson", fee_amount_minor=7300).status_code
        == 200
    )
    target = biller.attendance.read(target.lesson.id)
    replacement = next(row for row in target.participants if row.student_id == root.student_id)
    assert replacement.fee_amount_minor == 7300 and replacement.billing_frequency == "after_lesson"
    first = biller.detail(biller.generate())
    second = biller.detail(biller.generate("2027-01"))
    all_charges = [
        charge for result in [first, second] for bill in result.bills for charge in bill.charges
    ]
    assert len(all_charges) == 15 and len({row.participant_id for row in all_charges}) == 15
    assert replacement.id not in {row.participant_id for row in all_charges}
    original = next(row for row in all_charges if row.participant_id == root.participant_id)
    assert original.amount_minor == 7300 and original.lesson_id == source.lesson.id
    assert biller.detail(biller.generate()) == first


def test_shared_pair_with_confirmed_court_costs_is_70_each_and_snapshots_do_not_reprice(
    biller: Biller,
    owner: SessionResponse,
) -> None:
    source = biller.planner.source(fee=10000, with_venue=True)
    biller.catalog.update("class-types", source.class_type, fee_scope="lesson", fee_unit="hour")
    allocator = Allocator(biller.client, owner)
    court = allocator.court(source, rate=4000)
    proposed = allocator.court(source, "Not yet booked", 99999)
    plan = biller.planner.generate("2026-12")
    for lesson in plan.lessons:
        allocator.save(
            allocator.read(lesson.id),
            assignments=[assignment("court", court), assignment("court", proposed, "proposed")],
        )
    plan = biller.attendance.confirm(biller.planner.read(plan.month))
    result = biller.detail(biller.generate(courts=True))
    assert all(
        charge.amount_minor == 7000
        and charge.fee_amount_minor == 5000
        and charge.court_amount_minor == 2000
        for bill in result.bills
        for charge in bill.charges
    )
    allocator.save(allocator.read(plan.lessons[0].id), assignments=[])
    assert biller.detail(biller.generate(courts=True)) == result
    assert biller.detail(biller.generate(courts=False)) == result
    visitor = biller.catalog.create("students", name="Late visitor")
    roster = biller.attendance.read(plan.lessons[0].id)
    assert biller.attendance.add(roster, record_id(visitor)).status_code == 409
    assert (
        biller.attendance.add(roster, record_id(visitor), fee_amount_minor=3000).status_code == 201
    )
    updated = biller.detail(biller.generate())
    original_ids = {charge.id for bill in result.bills for charge in bill.charges}
    assert [
        charge for bill in updated.bills for charge in bill.charges if charge.id in original_ids
    ] == [charge for bill in result.bills for charge in bill.charges]


def test_unknown_confirmed_court_cost_is_rejected_atomically(
    biller: Biller, owner: SessionResponse
) -> None:
    source = biller.planner.source(fee=10000, with_venue=True)
    biller.catalog.update("class-types", source.class_type, fee_scope="lesson")
    allocator = Allocator(biller.client, owner)
    unknown = allocator.court(source, rate=None)
    draft = biller.planner.generate("2026-12")
    for lesson in draft.lessons:
        allocator.save(allocator.read(lesson.id), assignments=[assignment("court", unknown)])
    biller.attendance.confirm(biller.planner.read(draft.month))
    assert biller.generate(courts=True).status_code == 409
    assert biller.read().bills == []
    assert all(
        charge.amount_minor == 5000
        for bill in biller.detail(biller.generate()).bills
        for charge in bill.charges
    )


def test_explicit_unknown_court_override_does_not_bill_the_saved_known_rate(
    biller: Biller, owner: SessionResponse
) -> None:
    source = biller.planner.source(fee=10000, with_venue=True)
    biller.catalog.update("class-types", source.class_type, fee_scope="lesson")
    allocator = Allocator(biller.client, owner)
    court = allocator.court(source, rate=4000)
    plan = biller.planner.generate("2026-12")
    for lesson in plan.lessons:
        allocator.save(
            allocator.read(lesson.id),
            assignments=[
                assignment("court", court, override={"amount_minor": None, "unit": "hour"})
            ],
        )
    biller.attendance.confirm(biller.planner.read(plan.month))
    response = biller.generate(courts=True)
    assert response.status_code == 409 and "known rate" in response.text
    assert biller.read().bills == []


def test_concurrent_generation_and_receipt_retries_commit_once(biller: Biller) -> None:
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: biller.generate(), range(2)))
    assert responses[0].json() == responses[1].json()
    bill = biller.detail(responses[0]).bills[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        payments = list(pool.map(lambda _: biller.pay(bill, "same", amount_minor=5000), range(2)))
    assert payments[0].json() == payments[1].json()
    partial = biller.bill(payments[0])
    assert len(partial.receipts) == 1
    with ThreadPoolExecutor(max_workers=2) as pool:
        racing = list(pool.map(lambda key: biller.pay(partial, key), ["first", "second"]))
    assert sorted(response.status_code for response in racing) == [200, 409]


def test_replayed_settlement_does_not_pay_new_charges_added_to_monthly_bill(biller: Biller) -> None:
    source = biller.planner.source(fee=6500)
    plan = biller.planner.exclude_first(biller.planner.generate("2026-12"))
    plan = biller.attendance.confirm(plan)
    original = next(
        bill
        for bill in biller.detail(biller.generate()).bills
        if bill.student_id == record_id(source.students[0])
    )
    settled = biller.bill(biller.pay(original, "first-settlement"))
    empty = biller.bill(biller.pay(settled, "already-paid"))
    assert empty.receipts == settled.receipts
    roster = biller.attendance.read(plan.lessons[0].id)
    assert biller.attendance.add(roster, original.student_id).status_code == 201
    latest = next(bill for bill in biller.detail(biller.generate()).bills if bill.id == original.id)
    assert latest.balance_minor == 6500
    assert biller.bill(biller.pay(original, "first-settlement")).balance_minor == 6500
    assert biller.bill(biller.pay(settled, "already-paid")).balance_minor == 6500
    assert len(biller.read().bills[0].receipts) == 1


def test_permissions_csrf_business_isolation_and_database_unique_charge(
    biller: Biller,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    bill = biller.detail(biller.generate()).bills[0]
    assert biller.client.post(f"/api/v1/bills/{bill.id}/settle", json={}).status_code == 403
    assert (
        biller.client.post(
            "/api/v1/bills/missing/settle",
            json={"version": 1, "request_key": "x"},
            headers=biller.catalog.headers,
        ).status_code
        == 404
    )
    assert (
        biller.client.put(
            "/api/v1/participants/missing/billing",
            json={"version": 1, "billing_frequency": "monthly"},
            headers=biller.catalog.headers,
        ).status_code
        == 404
    )
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        charge = session.get(ChargeRecord, (bill.charges[0].id, owner.user.business_id))
        assert charge is not None
        duplicate = {
            column.name: getattr(charge, column.name) for column in ChargeRecord.__table__.columns
        }
        duplicate["id"] = "duplicate"
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(ChargeRecord(**duplicate))
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other academy", timezone="UTC"))
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = "other"
    assert biller.read().bills == []
    assert biller.pay(bill, "foreign").status_code == 404
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = owner.user.business_id
        user.role = "coach"
    assert biller.client.get("/api/v1/billing?month=2026-12").status_code == 403
    assert biller.generate().status_code == 403
    assert biller.pay(bill, "coach").status_code == 403


def test_receipts_allocations_and_retry_keys_survive_restart(
    biller: Biller, settings: Settings
) -> None:
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    original = biller.detail(biller.generate()).bills[0]
    biller.bill(biller.pay(original, "persisted", amount_minor=9000))
    saved = biller.read()
    with restart_client(biller.client, settings) as restarted:
        assert biller.detail(restarted.get("/api/v1/billing?month=2026-12")) == saved
        retry = restarted.post(
            f"/api/v1/bills/{original.id}/receipts",
            json={
                "version": original.version,
                "request_key": "persisted",
                "amount_minor": 9000,
            },
            headers=biller.catalog.headers,
        )
        assert len(biller.bill(retry).receipts) == 1


def test_integer_money_rounds_half_up_and_distributes_every_minor_unit() -> None:
    assert ChargePricing.amount(101, "hour", 30) == 51
    assert [ChargePricing.share(101, 3, index) for index in range(3)] == [34, 34, 33]
    with pytest.raises(CatalogConflict):
        ChargePricing.amount(9007199254740991, "hour", 120)


def test_paid_move_remains_original_month_income_without_destination_charge(biller: Biller) -> None:
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    january = biller.planner.generate("2027-01")
    january = biller.attendance.confirm(biller.planner.exclude_first(january))
    generated = biller.detail(biller.generate())
    biller.bill(biller.pay(generated.bills[0], "paid-before-move"))
    source = biller.attendance.read(december.lessons[0].id)
    target = biller.attendance.read(january.lessons[0].id)
    assert biller.attendance.move(source, target).status_code == 200
    saved = biller.detail(biller.generate())
    assert sum(bill.received_minor for bill in saved.bills) == 26000
    assert sum(len(bill.charges) for bill in saved.bills) == 8
    destination = biller.detail(biller.generate("2027-01"))
    assert sum(len(bill.charges) for bill in destination.bills) == 7
    assert sum(bill.received_minor for bill in destination.bills) == 0


def test_bookings_and_bills_retain_origin_currency_after_business_defaults_change(
    biller: Biller,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.currency = "USD"
        business.timezone = "America/New_York"
    assert {row.currency for row in biller.read().bookings} == {"SGD"}
    assert biller.read().business_timezone == "Asia/Singapore"
    assert {bill.currency for bill in biller.detail(biller.generate()).bills} == {"SGD"}
