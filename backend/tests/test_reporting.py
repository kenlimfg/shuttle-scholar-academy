from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import BusinessRecord, ReceiptRecord, UserRecord
from shuttle_scholar.reconciliation.schemas import EntitlementResponse, ReconciliationResponse
from shuttle_scholar.reporting.schemas import ExpenseResponse, ReportResponse
from tests.test_billing import Biller
from tests.test_lesson_resources import Allocator, assignment


class Reporter:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.client = client
        self.biller = Biller(client, owner)
        self.headers = self.biller.catalog.headers

    def read(self, month: str = "2026-12") -> ReportResponse:
        response = self.client.get(f"/api/v1/reports?month={month}")
        assert response.status_code == 200, response.text
        return ReportResponse.model_validate(response.json())

    def create(self, key: str, **fields: object) -> httpx.Response:
        response: httpx.Response = self.client.post(
            "/api/v1/expenses",
            headers=self.headers,
            json={
                "request_key": key,
                "month": "2026-12",
                "description": "Shuttlecocks",
                "amount_minor": 1500,
                **fields,
            },
        )
        return response

    def update(self, expense: ExpenseResponse, **fields: object) -> httpx.Response:
        response: httpx.Response = self.client.put(
            f"/api/v1/expenses/{expense.id}",
            headers=self.headers,
            json={
                "version": expense.version,
                "description": expense.description,
                "amount_minor": expense.amount_minor,
                **fields,
            },
        )
        return response

    def reverse(self, expense: ExpenseResponse) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/expenses/{expense.id}/reverse",
            headers=self.headers,
            json={"version": expense.version},
        )
        return response

    @staticmethod
    def expense(response: httpx.Response) -> ExpenseResponse:
        assert response.status_code in {200, 201}, response.text
        return ExpenseResponse.model_validate(response.json())

    def approve_absence(self, lesson_id: str) -> EntitlementResponse:
        attendance = self.biller.attendance
        roster = attendance.roster(attendance.mark(attendance.read(lesson_id), "absent"))
        pending = ReconciliationResponse.model_validate(
            self.client.get("/api/v1/reconciliation?month=2026-12").json()
        )
        candidate = next(
            row for row in pending.candidates if row.participant_id == roster.participants[0].id
        )
        response = self.client.post(
            f"/api/v1/participants/{roster.participants[0].id}/reconciliation",
            headers=self.headers,
            json={"version": roster.version, "bill_version": candidate.bill_version},
        )
        assert response.status_code == 200, response.text
        return EntitlementResponse.model_validate(response.json())


@pytest.fixture
def reporter(client: TestClient, owner: SessionResponse) -> Reporter:
    return Reporter(client, owner)


def test_estimates_use_confirmed_snapshots_and_separate_proposals_and_monthly_expenses(
    reporter: Reporter, owner: SessionResponse
) -> None:
    biller = reporter.biller
    source = biller.planner.source(fee=6500, with_venue=True)
    allocator = Allocator(reporter.client, owner)
    court = allocator.court(source, rate=4000)
    coach = allocator.coach(rate=2500)
    proposed = allocator.court(source, "Proposed court", 9000)
    unknown = allocator.coach("Proposed assistant", None)
    plan = biller.planner.generate("2026-12")
    assert reporter.read().lessons == []
    assert reporter.create("draft", lesson_id=plan.lessons[0].id).status_code == 409
    for lesson in plan.lessons:
        allocator.save(
            allocator.read(lesson.id),
            assignments=[
                assignment("court", court),
                assignment("coach", coach),
                assignment("court", proposed, "proposed"),
                assignment("coach", unknown, "proposed"),
            ],
        )
    plan = biller.attendance.confirm(biller.planner.read(plan.month))
    reporter.expense(reporter.create("monthly"))
    reporter.expense(reporter.create("lesson", lesson_id=plan.lessons[0].id, amount_minor=500))
    before = reporter.read()
    figures = before.totals[0]
    assert figures.attributable_income_minor == 52000
    assert figures.cash_received_minor == figures.outstanding_fees_minor == 0
    assert figures.confirmed_resource_cost_minor == 26000
    assert figures.proposed_resource_cost_minor == 36000
    assert figures.unknown_proposed_cost_count == 4
    assert figures.manual_lesson_cost_minor == 500 and figures.general_expense_minor == 1500
    assert figures.estimated_profit_minor == 24000
    assert [row.estimated_profit_minor for row in before.lessons] == [6000, 6500, 6500, 6500]
    assert all(day.figures[0].general_expense_minor == 0 for day in before.days)
    biller.catalog.update("class-types", source.class_type, fee_amount_minor=9900)
    biller.catalog.update("courts", court, hourly_rate_minor=8000)
    biller.catalog.update("coaches", coach, rate_amount_minor=5000)
    assert reporter.read() == before
    biller.detail(biller.generate())
    generated = reporter.read().totals[0]
    assert generated.attributable_income_minor == 52000
    assert generated.outstanding_fees_minor == 52000


def test_unknown_fees_or_booked_rates_make_profit_incomplete(
    reporter: Reporter, owner: SessionResponse
) -> None:
    biller = reporter.biller
    source = biller.planner.source(with_venue=True)
    allocator = Allocator(reporter.client, owner)
    court = allocator.court(source, rate=None)
    plan = biller.planner.generate("2026-12")
    allocator.save(allocator.read(plan.lessons[0].id), assignments=[assignment("court", court)])
    biller.attendance.confirm(biller.planner.read(plan.month))
    unknown = reporter.read()
    assert unknown.totals[0].unpriced_booking_count == 8
    assert unknown.totals[0].unknown_confirmed_cost_count == 1
    assert unknown.totals[0].estimated_profit_minor is None
    assert all(row.estimated_profit_minor is None for row in unknown.lessons)
    for booking in biller.read().bookings:
        latest = next(
            row for row in biller.read().bookings if row.participant_id == booking.participant_id
        )
        assert biller.override(latest, fee_amount_minor=0).status_code == 200
    priced = reporter.read()
    assert priced.totals[0].unpriced_booking_count == 0
    assert priced.lessons[0].estimated_profit_minor is None
    assert [row.estimated_profit_minor for row in priced.lessons[1:]] == [0, 0, 0]


def test_unknown_rate_override_does_not_fall_back_to_saved_known_cost(
    reporter: Reporter, owner: SessionResponse
) -> None:
    biller = reporter.biller
    source = biller.planner.source(fee=6500, with_venue=True)
    allocator = Allocator(reporter.client, owner)
    court = allocator.court(source, rate=4000)
    plan = biller.planner.generate("2026-12")
    allocator.save(
        allocator.read(plan.lessons[0].id),
        assignments=[assignment("court", court, override={"amount_minor": None, "unit": "hour"})],
    )
    biller.attendance.confirm(biller.planner.read(plan.month))
    report = reporter.read()
    assert report.lessons[0].confirmed_resource_cost_minor == 0
    assert report.lessons[0].unknown_confirmed_cost_count == 1
    assert report.lessons[0].estimated_profit_minor is None
    assert report.totals[0].estimated_profit_minor is None


def test_closed_lesson_retained_proposals_do_not_reappear_in_report(
    reporter: Reporter, owner: SessionResponse
) -> None:
    biller = reporter.biller
    source = biller.planner.source(fee=6500, with_venue=True)
    allocator = Allocator(reporter.client, owner)
    court = allocator.court(source, rate=4000)
    plan = biller.planner.generate("2026-12")
    closed_lesson = plan.lessons[-1]
    allocator.save(allocator.read(closed_lesson.id), assignments=[assignment("court", court)])
    plan = biller.planner.close(biller.planner.read(plan.month), "2026-12-28", "2026-12-28")
    biller.attendance.confirm(plan)
    report = reporter.read()
    assert len(report.lessons) == 3
    assert closed_lesson.id not in {row.lesson_id for row in report.lessons}
    assert report.totals[0].proposed_resource_cost_minor == 0
    assert report.totals[0].confirmed_resource_cost_minor == 0
    assert report.totals[0].attributable_income_minor == 39000


def test_receipt_date_determines_cash_month_and_does_not_change_attributable_income(
    reporter: Reporter, application: FastAPI, owner: SessionResponse
) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    biller.attendance.confirm(biller.planner.generate("2026-12"))
    original = biller.detail(biller.generate()).bills[0]
    biller.bill(biller.pay(original, "cash", amount_minor=9000))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        receipt = session.scalar(select(ReceiptRecord))
        assert receipt is not None
        receipt.created_at = datetime(2026, 12, 31, 16, tzinfo=UTC)
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.timezone = "UTC"
    december = reporter.read()
    assert december.business_timezone == "Asia/Singapore"
    assert december.totals[0].attributable_income_minor == 52000
    assert december.totals[0].outstanding_fees_minor == 43000
    assert december.totals[0].cash_received_minor == 0
    biller.attendance.confirm(biller.planner.generate("2027-01"))
    january = reporter.read("2027-01")
    assert january.business_timezone == "UTC"
    assert january.totals[0].cash_received_minor == 9000
    receipt_day = next(row for row in january.days if row.date.isoformat() == "2027-01-01")
    assert receipt_day.figures[0].cash_received_minor == 9000
    assert all(row.cash_received_minor == 0 for row in january.lessons)


def test_move_attributes_original_charge_once_to_destination_and_retains_original_debt(
    reporter: Reporter,
) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    january = biller.attendance.confirm(
        biller.planner.exclude_first(biller.planner.generate("2027-01"))
    )
    biller.detail(biller.generate())
    assert (
        biller.attendance.move(
            biller.attendance.read(december.lessons[0].id),
            biller.attendance.read(january.lessons[0].id),
        ).status_code
        == 200
    )
    assert reporter.read().totals[0].attributable_income_minor == 45500
    assert reporter.read().totals[0].outstanding_fees_minor == 52000
    destination = reporter.read("2027-01")
    assert destination.totals[0].attributable_income_minor == 52000
    assert destination.totals[0].outstanding_fees_minor == 0
    biller.detail(biller.generate("2027-01"))
    assert reporter.read("2027-01").totals[0].attributable_income_minor == 52000


def test_credit_defers_missed_income_and_target_keeps_full_income_without_new_cash(
    reporter: Reporter,
) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    biller.attendance.confirm(biller.planner.generate("2027-01"))
    for bill in biller.detail(biller.generate()).bills:
        biller.bill(biller.pay(bill, bill.id))
    entitlement = reporter.approve_absence(december.lessons[0].id)
    figures = reporter.read().totals[0]
    assert figures.attributable_income_minor == 45500 and figures.unused_credits_minor == 6500
    target = next(
        row
        for row in biller.detail(biller.generate("2027-01")).bills
        if row.student_id == entitlement.student_id
    )
    response = reporter.client.post(
        f"/api/v1/reconciliation/{entitlement.id}/apply-credit",
        headers=reporter.headers,
        json={
            "version": entitlement.version,
            "target_bill_id": target.id,
            "bill_version": target.version,
        },
    )
    assert response.status_code == 200, response.text
    january = reporter.read("2027-01").totals[0]
    assert january.attributable_income_minor == 52000
    assert january.outstanding_fees_minor == 45500
    assert january.cash_received_minor == january.unused_credits_minor == 0
    assert reporter.read().totals[0].attributable_income_minor == 45500


def test_makeup_income_is_counted_once_and_reversal_restores_origin(reporter: Reporter) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    december = biller.attendance.confirm(biller.planner.generate("2026-12"))
    january = biller.attendance.confirm(
        biller.planner.exclude_first(biller.planner.generate("2027-01"))
    )
    for bill in biller.detail(biller.generate()).bills:
        biller.bill(biller.pay(bill, bill.id))
    entitlement = reporter.approve_absence(december.lessons[0].id)
    target = biller.attendance.read(january.lessons[0].id)
    response = reporter.client.post(
        f"/api/v1/reconciliation/{entitlement.id}/makeup",
        headers=reporter.headers,
        json={
            "version": entitlement.version,
            "target_lesson_id": target.lesson.id,
            "target_version": target.version,
        },
    )
    assert response.status_code == 200, response.text
    makeup = EntitlementResponse.model_validate(response.json())
    assert reporter.read().totals[0].attributable_income_minor == 45500
    assert reporter.read("2027-01").totals[0].attributable_income_minor == 52000
    response = reporter.client.post(
        f"/api/v1/reconciliation/{makeup.id}/reverse",
        headers=reporter.headers,
        json={"version": makeup.version},
    )
    assert response.status_code == 200, response.text
    assert reporter.read().totals[0].attributable_income_minor == 52000
    assert reporter.read("2027-01").totals[0].attributable_income_minor == 45500


def test_unpaid_cancellation_removes_income_and_balance_without_paid_credit(
    reporter: Reporter,
) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    plan = biller.attendance.confirm(biller.planner.generate("2026-12"))
    biller.detail(biller.generate())
    reporter.approve_absence(plan.lessons[0].id)
    totals = reporter.read().totals[0]
    assert totals.attributable_income_minor == totals.outstanding_fees_minor == 45500
    assert totals.cash_received_minor == totals.unused_credits_minor == 0


def test_expense_retries_versions_corrections_reversals_and_restart(
    reporter: Reporter,
    settings: Settings,
    owner: SessionResponse,
) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _: reporter.create("retry"), range(2)))
    original = reporter.expense(replies[0])
    assert reporter.expense(replies[1]) == original
    assert len(reporter.read().expenses) == 1
    assert reporter.create("retry", amount_minor=2000).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(lambda amount: reporter.update(original, amount_minor=amount), [2000, 3000])
        )
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    updated = reporter.expense(next(reply for reply in replies if reply.status_code == 200))
    assert updated.version == original.version + 1
    assert reporter.reverse(original).status_code == 409
    reversed_expense = reporter.expense(reporter.reverse(updated))
    assert reversed_expense.is_reversed
    assert reporter.update(reversed_expense, amount_minor=1).status_code == 409
    saved = reporter.read()
    assert saved.totals[0].general_expense_minor == 0
    assert len(saved.expenses) == 1
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as restarted:
        restarted.cookies.update(reporter.client.cookies)
        assert Reporter(restarted, owner).read() == saved


def test_expenses_snapshot_currencies_and_never_sum_unlike_currencies(
    reporter: Reporter,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    biller = reporter.biller
    biller.planner.source(fee=6500)
    plan = biller.attendance.confirm(biller.planner.generate("2026-12"))
    reporter.expense(reporter.create("sgd"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        business = session.get(BusinessRecord, owner.user.business_id)
        assert business is not None
        business.currency = "USD"
    reporter.expense(reporter.create("usd", amount_minor=1000))
    lesson = reporter.expense(
        reporter.create("lesson", lesson_id=plan.lessons[0].id, amount_minor=500)
    )
    assert lesson.currency == "SGD"
    report = reporter.read()
    assert report.currency == "USD"
    assert [row.currency for row in report.totals] == ["SGD", "USD"]
    assert [row.estimated_profit_minor for row in report.totals] == [50000, -1000]
    assert reporter.read().days[0].figures[0].general_expense_minor == 0


def test_expense_validation_permissions_and_business_isolation(
    reporter: Reporter,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    assert reporter.create("zero", amount_minor=0).status_code == 422
    assert reporter.create("fraction", amount_minor=1.5).status_code == 422
    assert reporter.create("empty", description="  ").status_code == 422
    assert reporter.create("year-zero", month="0000-12").status_code == 422
    assert reporter.create("missing", lesson_id="missing").status_code == 404
    assert reporter.client.post("/api/v1/expenses", json={}).status_code == 403
    expense = reporter.expense(reporter.create("original"))
    database = cast(Database, application.state.database)
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other Academy", timezone="UTC"))
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = "other"
    assert reporter.read().expenses == []
    assert reporter.update(expense).status_code == reporter.reverse(expense).status_code == 404
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = owner.user.business_id
        user.role = "coach"
    assert reporter.client.get("/api/v1/reports?month=2026-12").status_code == 403
    assert reporter.create("coach").status_code == 403
    assert reporter.update(expense).status_code == reporter.reverse(expense).status_code == 403
