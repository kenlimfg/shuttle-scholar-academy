from concurrent.futures import ThreadPoolExecutor
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from shuttle_scholar.attendance.domain import AttendanceStatus
from shuttle_scholar.attendance.schemas import AttendanceResponse
from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.billing.schemas import BillResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    CreditAllocationRecord,
    LessonEntitlementRecord,
    UserRecord,
)
from shuttle_scholar.reconciliation.schemas import (
    EntitlementResponse,
    ReconciliationCandidate,
    ReconciliationResponse,
)
from tests.support import restart_client
from tests.test_billing import Biller


class Reconciler:
    def __init__(self, client: TestClient, owner: SessionResponse) -> None:
        self.biller = Biller(client, owner)
        self.client = client
        self.headers = self.biller.catalog.headers

    def read(self, month: str = "2026-12") -> ReconciliationResponse:
        response = self.client.get(f"/api/v1/reconciliation?month={month}")
        assert response.status_code == 200, response.text
        return ReconciliationResponse.model_validate(response.json())

    def prepare(self, *, paid: bool = True, partial: bool = False) -> ReconciliationCandidate:
        self.biller.planner.source(fee=6500)
        plan = self.biller.attendance.confirm(self.biller.planner.generate("2026-12"))
        bills = self.biller.detail(self.biller.generate()).bills
        if paid:
            self.biller.bill(self.biller.pay(bills[0], "initial"))
        elif partial:
            self.biller.bill(self.biller.pay(bills[0], "partial", amount_minor=1000))
        roster = self.biller.attendance.read(plan.lessons[0].id)
        self.biller.attendance.roster(self.biller.attendance.mark(roster, "absent"))
        return self.read().candidates[0]

    def approve(self, candidate: ReconciliationCandidate) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/participants/{candidate.participant_id}/reconciliation",
            json={
                "version": candidate.version,
                "bill_version": candidate.bill_version,
                "note": "Approved absence",
            },
            headers=self.headers,
        )
        return response

    def carry_forward(self, candidate: ReconciliationCandidate) -> AttendanceResponse:
        return self.biller.attendance.roster(
            self.client.post(
                f"/api/v1/participants/{candidate.participant_id}/advance-notice",
                headers=self.headers,
                json={
                    "version": candidate.version,
                    "bill_version": candidate.bill_version,
                    "carry_over": True,
                },
            )
        )

    def action(
        self, entitlement: EntitlementResponse, operation: str, **fields: object
    ) -> httpx.Response:
        response: httpx.Response = self.client.post(
            f"/api/v1/reconciliation/{entitlement.id}/{operation}",
            json={"version": entitlement.version, "note": "Coach correction", **fields},
            headers=self.headers,
        )
        return response

    def later_bill(self, student_id: str, *, exclude: bool = False) -> BillResponse:
        plan = self.biller.planner.generate("2027-01")
        if exclude:
            plan = self.biller.planner.exclude_first(plan)
        self.biller.attendance.confirm(plan)
        return next(
            row
            for row in self.biller.detail(self.biller.generate("2027-01")).bills
            if row.student_id == student_id
        )

    @staticmethod
    def entitlement(response: httpx.Response) -> EntitlementResponse:
        assert response.status_code == 200, response.text
        return EntitlementResponse.model_validate(response.json())


@pytest.fixture
def reconciler(client: TestClient, owner: SessionResponse) -> Reconciler:
    return Reconciler(client, owner)


def test_paid_advance_notice_frees_place_and_creates_one_reversible_rollover(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    attendance = reconciler.biller.attendance
    roster = attendance.read(candidate.lesson_id)
    unmarked = attendance.roster(attendance.mark(roster, "unmarked"))
    url = f"/api/v1/participants/{candidate.participant_id}/advance-notice"
    preview = reconciler.client.get(url)
    assert preview.status_code == 200 and preview.json()["can_carry_over"]
    action = {
        "version": unmarked.version,
        "bill_version": candidate.bill_version,
        "carry_over": True,
    }
    saved = AttendanceResponse.model_validate(
        reconciler.client.post(url, headers=reconciler.headers, json=action).json()
    )
    assert saved.lesson.participant_count == unmarked.lesson.participant_count - 1
    student = next(row for row in saved.participants if row.id == candidate.participant_id)
    assert student.advance_notice and student.paid_rollover and not student.effective_included
    assert student.attendance_status == AttendanceStatus.UNMARKED and student.included
    assert reconciler.client.post(url, headers=reconciler.headers, json=action).status_code == 409
    ledger = reconciler.read().entitlements
    assert len(ledger) == 1 and ledger[0].amount_minor == 6500
    assert ledger[0].status == "available"
    assert attendance.mark(saved, "present").status_code == 409
    restored = attendance.roster(
        reconciler.client.post(
            f"/api/v1/participants/{student.id}/restore-place",
            headers=reconciler.headers,
            json={"version": saved.version},
        )
    )
    assert restored.participants == unmarked.participants
    assert restored.lesson.participant_count == unmarked.lesson.participant_count
    assert reconciler.read().entitlements[0].status == "reversed"


def test_unpaid_advance_notice_does_not_create_a_credit_or_change_the_bill(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare(paid=False)
    bill = reconciler.biller.read().bills[0]
    url = f"/api/v1/participants/{candidate.participant_id}/advance-notice"
    options = reconciler.client.get(url).json()
    assert not options["can_carry_over"]
    body = {
        "version": candidate.version,
        "bill_version": candidate.bill_version,
        "carry_over": True,
    }
    assert reconciler.client.post(url, headers=reconciler.headers, json=body).status_code == 409
    body["carry_over"] = False
    result = reconciler.client.post(url, headers=reconciler.headers, json=body)
    assert result.status_code == 200 and result.json()["participants"][0]["advance_notice"]
    assert reconciler.read().entitlements == [] and reconciler.biller.read().bills[0] == bill


def test_restoring_notice_cannot_erase_a_consumed_credit(reconciler: Reconciler) -> None:
    candidate = reconciler.prepare()
    url = f"/api/v1/participants/{candidate.participant_id}"
    saved = reconciler.carry_forward(candidate)
    entitlement = reconciler.read().entitlements[0]
    carried = reconciler.biller.read("2027-01").carryovers
    assert [(row.id, row.student_id, row.amount_minor) for row in carried] == [
        (entitlement.id, candidate.student_id, 6500)
    ]
    assert carried[0].apply_on_prepare
    assert reconciler.read().entitlements == [entitlement]
    later = reconciler.later_bill(candidate.student_id)
    assert later.total_minor == 26000 and later.balance_minor == 19500
    assert [row.id for row in later.applied_carryovers] == [entitlement.id]
    assert later.applied_carryovers[0].source_month == "2026-12"
    assert later.applied_carryovers[0].original_bill_month == "2026-12"
    assert reconciler.biller.read("2027-01").carryovers == []
    applied = reconciler.read().entitlements[0]
    assert [event.action for event in applied.events] == ["approved_paid", "credit_applied"]
    assert applied.events[-1].target_bill_id == later.id
    assert reconciler.biller.detail(reconciler.biller.generate("2027-01")).bills[0] == later
    blocked = reconciler.client.post(
        url + "/restore-place", headers=reconciler.headers, json={"version": saved.version}
    )
    assert blocked.status_code == 409 and "has been used" in blocked.json()["detail"]
    assert reconciler.biller.attendance.read(candidate.lesson_id).participants[0].advance_notice
    bill = next(row for row in reconciler.biller.read("2027-01").bills if row.id == later.id)
    assert bill.credited_minor == entitlement.amount_minor and bill.received_minor == 0
    assert reconciler.read().entitlements[0].version == applied.version
    reconciler.entitlement(reconciler.action(applied, "reverse"))
    restored = reconciler.biller.attendance.read(candidate.lesson_id)
    assert (
        restored.participants[0].effective_included and not restored.participants[0].advance_notice
    )


def test_paid_absence_carries_65_and_reduces_later_260_to_195_once(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    assert entitlement.status == "available" and entitlement.amount_minor == 6500
    assert not reconciler.biller.read("2027-01").carryovers[0].apply_on_prepare
    assert reconciler.read().candidates == []
    assert reconciler.read("2030-01").entitlements == [entitlement]
    assert reconciler.approve(candidate).status_code == 409
    later = reconciler.later_bill(candidate.student_id)
    applied = reconciler.entitlement(
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
    )
    assert applied.status == "credit_applied"
    assert reconciler.biller.read("2027-01").carryovers == []
    saved = next(row for row in reconciler.biller.read("2027-01").bills if row.id == later.id)
    assert saved.total_minor == 26000 and saved.balance_minor == 19500
    assert saved.credited_minor == 6500 and saved.received_minor == 0
    assert (
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        ).status_code
        == 409
    )
    paid = reconciler.biller.bill(reconciler.biller.pay(saved, "remaining"))
    assert paid.balance_minor == 0 and paid.received_minor == 19500
    assert sum(row.received_minor for row in reconciler.biller.read().bills) == 26000


@pytest.mark.parametrize("receipt,expected_credit", [(1000, 6500), (24000, 0)])
def test_reprepare_existing_month_uses_only_whole_carryovers_and_keeps_receipts(
    reconciler: Reconciler, receipt: int, expected_credit: int
) -> None:
    candidate = reconciler.prepare()
    biller = reconciler.biller
    original = biller.read().bills[0]
    later = reconciler.later_bill(candidate.student_id)
    partial = biller.bill(biller.pay(later, "january-partial", amount_minor=receipt))
    reconciler.carry_forward(candidate)
    before = biller.read("2027-01")
    assert before.bills[0] == partial and len(before.carryovers) == 1

    with ThreadPoolExecutor(max_workers=2) as pool:
        prepared = list(pool.map(lambda _: biller.detail(biller.generate("2027-01")), range(2)))
    assert prepared[0] == prepared[1]
    bill = prepared[0].bills[0]
    assert bill.receipts == partial.receipts and bill.received_minor == receipt
    assert bill.credited_minor == expected_credit
    assert bill.balance_minor == bill.total_minor - receipt - expected_credit
    assert len(prepared[0].carryovers) == (0 if expected_credit else 1)
    assert biller.read().bills[0].receipts == original.receipts


def test_preparation_does_not_consume_carryover_on_after_lesson_bills(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    reconciler.carry_forward(candidate)
    biller = reconciler.biller
    biller.attendance.confirm(biller.planner.generate("2027-01"))
    for booking in biller.read("2027-01").bookings:
        if booking.student_id == candidate.student_id:
            assert biller.override(booking, billing_frequency="after_lesson").status_code == 200
    prepared = biller.detail(biller.generate("2027-01"))
    student_bills = [bill for bill in prepared.bills if bill.student_id == candidate.student_id]
    assert len(student_bills) == 4 and all(bill.balance_minor == 6500 for bill in student_bills)
    assert all(not bill.applied_carryovers for bill in prepared.bills)
    assert len(prepared.carryovers) == 1 and prepared.carryovers[0].apply_on_prepare


def test_makeup_booked_before_preparation_leaves_the_other_january_lessons_at_full_price(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    reconciler.carry_forward(candidate)
    carryover = reconciler.read().entitlements[0]
    biller = reconciler.biller
    plan = biller.attendance.confirm(
        biller.planner.exclude_first(biller.planner.generate("2027-01"))
    )
    target = biller.attendance.read(plan.lessons[0].id)
    makeup = reconciler.entitlement(
        reconciler.action(
            carryover,
            "makeup",
            target_lesson_id=target.lesson.id,
            target_version=target.version,
        )
    )
    prepared = biller.detail(biller.generate("2027-01"))
    bill = next(row for row in prepared.bills if row.student_id == candidate.student_id)
    assert len(bill.charges) == 3 and bill.balance_minor == bill.total_minor == 19500
    assert bill.received_minor == bill.credited_minor == 0
    assert not bill.applied_carryovers and not prepared.carryovers
    assert reconciler.read().entitlements == [makeup]


def test_unpaid_cancellation_waives_debt_without_creating_credit_and_can_reverse(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare(paid=False)
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    assert entitlement.status == "cancelled_unpaid"
    assert entitlement.amount_minor == 0 and entitlement.waived_minor == 6500
    bill = next(
        row for row in reconciler.biller.read().bills if row.student_id == candidate.student_id
    )
    assert bill.balance_minor == 19500 and bill.waived_minor == 6500 and bill.received_minor == 0
    roster = reconciler.biller.attendance.read(candidate.lesson_id)
    assert reconciler.biller.attendance.mark(roster, "present").status_code == 409
    reversed_decision = reconciler.entitlement(reconciler.action(entitlement, "reverse"))
    assert reversed_decision.status == "reversed" and len(reversed_decision.events) == 2
    bill = next(row for row in reconciler.biller.read().bills if row.id == bill.id)
    assert bill.balance_minor == 26000 and bill.waived_minor == 0
    roster = reconciler.biller.attendance.read(candidate.lesson_id)
    assert reconciler.biller.attendance.mark(roster, "present").status_code == 200


def test_partial_payment_is_rejected_without_losing_receipt_or_waiving_balance(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare(paid=False, partial=True)
    assert candidate.received_minor == 1000
    before = reconciler.biller.read()
    response = reconciler.approve(candidate)
    assert response.status_code == 409 and "partially paid" in response.text
    assert reconciler.read().entitlements == [] and reconciler.biller.read() == before
    paid = reconciler.biller.bill(reconciler.biller.pay(before.bills[0], "complete"))
    assert paid.balance_minor == 0
    assert reconciler.approve(candidate).status_code == 409
    assert (
        reconciler.entitlement(reconciler.approve(reconciler.read().candidates[0])).amount_minor
        == 6500
    )


def test_makeup_uses_existing_move_chain_and_reversal_restores_roster_with_audit(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    later = reconciler.later_bill(candidate.student_id, exclude=True)
    target = reconciler.biller.attendance.read(
        reconciler.biller.planner.read("2027-01").lessons[0].id
    )
    makeup = reconciler.entitlement(
        reconciler.action(
            entitlement,
            "makeup",
            target_lesson_id=target.lesson.id,
            target_version=target.version,
        )
    )
    source = reconciler.biller.attendance.read(candidate.lesson_id)
    assert source.participants[0].booking_status == "moved"
    assert source.participants[0].moved_to_participant_id == makeup.replacement_participant_id
    destination = reconciler.biller.attendance.read(target.lesson.id)
    assert destination.participants[0].root_participant_id == candidate.participant_id
    assert (
        reconciler.action(
            makeup,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        ).status_code
        == 409
    )
    assert (
        len(reconciler.biller.detail(reconciler.biller.generate("2027-01")).bills[0].charges) == 3
    )
    undone = reconciler.entitlement(reconciler.action(makeup, "reverse"))
    assert [event.action for event in undone.events] == ["approved_paid", "makeup", "reversed"]
    assert undone.events[-1].replacement_participant_id == makeup.replacement_participant_id
    source = reconciler.biller.attendance.read(candidate.lesson_id)
    destination = reconciler.biller.attendance.read(target.lesson.id)
    assert source.participants[0].booking_status == "booked"
    assert not destination.participants[0].effective_included
    reapproved = reconciler.entitlement(reconciler.approve(reconciler.read().candidates[0]))
    assert reapproved.id == entitlement.id and reapproved.status == "available"


def test_makeup_reversal_requires_attendance_correction_and_preserves_present_lesson(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    reconciler.later_bill(candidate.student_id, exclude=True)
    target = reconciler.biller.attendance.read(
        reconciler.biller.planner.read("2027-01").lessons[0].id
    )
    makeup = reconciler.entitlement(
        reconciler.action(
            entitlement,
            "makeup",
            target_lesson_id=target.lesson.id,
            target_version=target.version,
        )
    )
    target = reconciler.biller.attendance.read(target.lesson.id)
    present = reconciler.biller.attendance.roster(
        reconciler.biller.attendance.mark(target, "present")
    )
    assert reconciler.action(makeup, "reverse").status_code == 409
    assert reconciler.biller.attendance.read(target.lesson.id) == present
    reconciler.biller.attendance.roster(reconciler.biller.attendance.mark(present, "unmarked"))
    assert reconciler.action(makeup, "reverse").status_code == 200


def test_credit_reversal_retains_allocations_and_receipts_and_can_be_reapplied(
    reconciler: Reconciler,
    application: FastAPI,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    later = reconciler.later_bill(candidate.student_id)
    applied = reconciler.entitlement(
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
    )
    later = next(row for row in reconciler.biller.read("2027-01").bills if row.id == later.id)
    settled = reconciler.biller.bill(reconciler.biller.pay(later, "later-cash"))
    reconciler.entitlement(reconciler.action(applied, "reverse"))
    restored = next(row for row in reconciler.biller.read("2027-01").bills if row.id == later.id)
    assert restored.balance_minor == 6500 and restored.receipts == settled.receipts
    reapproved = reconciler.entitlement(reconciler.approve(reconciler.read().candidates[0]))
    assert (
        reconciler.action(
            reapproved,
            "apply-credit",
            target_bill_id=restored.id,
            bill_version=restored.version,
        ).status_code
        == 200
    )
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        allocations = list(session.scalars(select(CreditAllocationRecord)))
        assert len(allocations) == 2
        assert sum(row.is_active for row in allocations) == 1


def test_credit_requires_later_same_student_bill_and_prevents_recursive_credit(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    original = reconciler.biller.read().bills[0]
    assert (
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=original.id,
            bill_version=original.version,
        ).status_code
        == 409
    )
    later = reconciler.later_bill(candidate.student_id)
    foreign = next(row for row in reconciler.biller.read("2027-01").bills if row.id != later.id)
    assert (
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=foreign.id,
            bill_version=foreign.version,
        ).status_code
        == 409
    )
    assert (
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version + 1,
        ).status_code
        == 409
    )
    reconciler.entitlement(
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
    )
    target = reconciler.biller.attendance.read(later.charges[0].lesson_id)
    reconciler.biller.attendance.roster(reconciler.biller.attendance.mark(target, "absent"))
    incoming = reconciler.read("2027-01").candidates[0]
    response = reconciler.approve(incoming)
    assert response.status_code == 409 and "incoming credit" in response.text


def test_concurrent_approval_and_makeup_vs_credit_can_consume_only_once(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    with ThreadPoolExecutor(max_workers=2) as pool:
        approvals = list(pool.map(lambda _: reconciler.approve(candidate), range(2)))
    assert sorted(row.status_code for row in approvals) == [200, 409]
    entitlement = reconciler.read().entitlements[0]
    later = reconciler.later_bill(candidate.student_id, exclude=True)
    target = reconciler.biller.attendance.read(
        reconciler.biller.planner.read("2027-01").lessons[0].id
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        credit = pool.submit(
            reconciler.action,
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
        makeup = pool.submit(
            reconciler.action,
            entitlement,
            "makeup",
            target_lesson_id=target.lesson.id,
            target_version=target.version,
        )
        results = [credit.result(), makeup.result()]
    assert sorted(row.status_code for row in results) == [200, 409]
    saved = reconciler.read().entitlements[0]
    assert saved.status in {"makeup", "credit_applied"} and len(saved.events) == 2


def test_permission_csrf_business_isolation_and_duplicate_entitlement_constraint(
    reconciler: Reconciler,
    application: FastAPI,
    owner: SessionResponse,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    assert (
        reconciler.client.post(
            f"/api/v1/reconciliation/{entitlement.id}/reverse",
            json={"version": entitlement.version},
        ).status_code
        == 403
    )
    database = cast(Database, application.state.database)
    with database.open_session() as session:
        row = session.get(LessonEntitlementRecord, (entitlement.id, owner.user.business_id))
        assert row is not None
        fields = {
            column.name: getattr(row, column.name)
            for column in LessonEntitlementRecord.__table__.columns
        }
        fields["id"] = "duplicate"
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(LessonEntitlementRecord(**fields))
    with database.session_factory.begin() as session:
        session.add(BusinessRecord(id="other", name="Other academy"))
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = "other"
    assert reconciler.read().entitlements == []
    assert reconciler.action(entitlement, "reverse").status_code == 404
    assert reconciler.approve(candidate).status_code == 404
    with database.session_factory.begin() as session:
        user = session.get(UserRecord, owner.user.id)
        assert user is not None
        user.business_id = owner.user.business_id
        user.role = "coach"
    assert reconciler.client.get("/api/v1/reconciliation?month=2026-12").status_code == 403
    assert reconciler.action(entitlement, "reverse").status_code == 403


def test_reconciliation_audit_and_credit_survive_restart(
    reconciler: Reconciler,
    settings: Settings,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    later = reconciler.later_bill(candidate.student_id)
    reconciler.entitlement(
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
    )
    before = reconciler.read()
    with restart_client(reconciler.client, settings) as restarted:
        response = restarted.get("/api/v1/reconciliation?month=2026-12")
        assert ReconciliationResponse.model_validate(response.json()) == before


def test_credit_spreads_over_smaller_later_charges_without_changing_cash(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    entitlement = reconciler.entitlement(reconciler.approve(candidate))
    reconciler.biller.attendance.confirm(reconciler.biller.planner.generate("2027-01"))
    for booking in reconciler.biller.read("2027-01").bookings:
        if booking.student_id != candidate.student_id:
            continue
        current = next(
            row
            for row in reconciler.biller.read("2027-01").bookings
            if row.participant_id == booking.participant_id
        )
        assert reconciler.biller.override(current, fee_amount_minor=2000).status_code == 200
    later = next(
        row
        for row in reconciler.biller.detail(reconciler.biller.generate("2027-01")).bills
        if row.student_id == candidate.student_id
    )
    reconciler.entitlement(
        reconciler.action(
            entitlement,
            "apply-credit",
            target_bill_id=later.id,
            bill_version=later.version,
        )
    )
    saved = next(row for row in reconciler.biller.read("2027-01").bills if row.id == later.id)
    assert saved.total_minor == 8000 and saved.balance_minor == 1500
    assert [charge.credited_minor for charge in saved.charges] == [2000, 2000, 2000, 500]
    assert saved.received_minor == 0


def test_preexisting_move_approves_the_terminal_absence_against_original_paid_charge(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare()
    reconciler.later_bill(candidate.student_id, exclude=True)
    target = reconciler.biller.attendance.read(
        reconciler.biller.planner.read("2027-01").lessons[0].id
    )
    source = reconciler.biller.attendance.read(candidate.lesson_id)
    assert reconciler.biller.attendance.move(source, target).status_code == 200
    target = reconciler.biller.attendance.read(target.lesson.id)
    reconciler.biller.attendance.roster(reconciler.biller.attendance.mark(target, "absent"))
    assert reconciler.read().candidates == []
    moved_candidate = reconciler.read("2027-01").candidates[0]
    assert moved_candidate.charge_id == candidate.charge_id
    entitlement = reconciler.entitlement(reconciler.approve(moved_candidate))
    assert entitlement.participant_id == moved_candidate.participant_id
    assert entitlement.amount_minor == 6500 and entitlement.charge_id == candidate.charge_id
    carried = reconciler.biller.read("2027-02").carryovers[0]
    assert carried.source_month == "2027-01" and carried.original_bill_month == "2026-12"
    target = reconciler.biller.attendance.read(target.lesson.id)
    assert reconciler.biller.attendance.mark(target, "present").status_code == 409
    another = reconciler.biller.attendance.read(
        reconciler.biller.planner.read("2027-01").lessons[1].id
    )
    assert reconciler.biller.attendance.move(target, another).status_code == 409
    assert reconciler.approve(candidate).status_code == 409


def test_stale_unpaid_approval_cannot_turn_a_new_receipt_into_an_unrequested_credit(
    reconciler: Reconciler,
) -> None:
    candidate = reconciler.prepare(paid=False)
    original = next(
        row for row in reconciler.biller.read().bills if row.student_id == candidate.student_id
    )
    reconciler.biller.bill(reconciler.biller.pay(original, "concurrent-payment"))
    assert reconciler.approve(candidate).status_code == 409
    assert reconciler.read().entitlements == []
    refreshed = reconciler.read().candidates[0]
    assert (
        refreshed.version == candidate.version and refreshed.bill_version != candidate.bill_version
    )
    approved = reconciler.entitlement(reconciler.approve(refreshed))
    assert approved.status == "available" and approved.amount_minor == 6500
