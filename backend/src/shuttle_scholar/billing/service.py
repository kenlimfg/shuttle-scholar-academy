import hashlib
import json
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.billing.domain import ChargePricing
from shuttle_scholar.billing.schemas import (
    Allocation,
    BillingResponse,
    BillResponse,
    BookingBilling,
    BookingBillingRequest,
    ChargeResponse,
    GenerateChargesRequest,
    ReceiptRequest,
    ReceiptResponse,
    SettlementRequest,
)
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import (
    BillingFrequency,
    CatalogConflict,
    CatalogNotFound,
    FeeScope,
    RateUnit,
    StaleCatalogVersion,
)
from shuttle_scholar.persistence.models import (
    BillingRequestRecord,
    BillRecord,
    BusinessRecord,
    ChargeRecord,
    CreditAllocationRecord,
    LessonChangeRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    LessonResourceRecord,
    MonthlyPlanRecord,
    ReceiptAllocationRecord,
    ReceiptRecord,
)
from shuttle_scholar.planning.domain import PlanningMonth, PlanStatus
from shuttle_scholar.reconciliation.domain import EntitlementStatus
from shuttle_scholar.reconciliation.ledger import ReconciliationLedger


@dataclass(frozen=True)
class BookingSource:
    participant: LessonParticipantRecord
    lesson: LessonRecord
    plan: MonthlyPlanRecord

    @property
    def awaiting_student_reply(self) -> bool:
        return not self.participant.reply_confirmed and not self.participant.operational_added


@dataclass(frozen=True)
class PricedBooking:
    fee: int
    court: int
    split_count: int


class BillingService(OwnerCatalogAccess):
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        super().__init__(session, identity)
        self.actor_id = identity.user.id
        self.ledger = ReconciliationLedger(session, self.business_id)

    def read_bill(self, bill_id: str) -> BillResponse:
        bill = self.session.get(BillRecord, (bill_id, self.business_id))
        if bill is None:
            raise CatalogNotFound("Bill not found.")
        return self._bill_response(bill)

    def read(self, month: str) -> BillingResponse:
        roots = self._roots(month)
        charges = self._charges_by_participant()
        awaiting = self._awaiting_replies(roots)
        bookings: list[BookingBilling] = []
        for source in roots:
            participant, lesson = source.participant, source.lesson
            charge = charges.get(participant.id)
            issue = None
            amount = charge.amount_minor if charge is not None else None
            if charge is None:
                try:
                    price = self._price(source, roots, charges, include_court_costs=False)
                    amount = price.fee + price.court
                except CatalogConflict as error:
                    issue = str(error)
            bookings.append(
                BookingBilling(
                    participant_id=participant.id,
                    lesson_id=lesson.id,
                    lesson_title=lesson.title,
                    starts_at=lesson.starts_at,
                    student_id=participant.student_id,
                    student_name=participant.student_name,
                    billing_frequency=BillingFrequency(participant.billing_frequency),
                    version=lesson.attendance_version,
                    fee_amount_minor=participant.fee_amount_minor,
                    fee_unit=RateUnit(participant.fee_unit),
                    fee_scope=FeeScope(participant.fee_scope),
                    fee_duration_minutes=participant.fee_duration_minutes,
                    currency=participant.fee_currency,
                    amount_minor=amount,
                    pricing_issue=issue,
                    charge_id=charge.id if charge is not None else None,
                    awaiting_reply=charge is None and participant.id in awaiting,
                    awaiting_student_reply=charge is None and source.awaiting_student_reply,
                )
            )
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        plans = self.session.scalar(
            select(MonthlyPlanRecord).where(
                MonthlyPlanRecord.business_id == self.business_id,
                MonthlyPlanRecord.month == month,
            )
        )
        bills = self.session.scalars(
            select(BillRecord)
            .where(BillRecord.business_id == self.business_id, BillRecord.month == month)
            .order_by(BillRecord.student_name, BillRecord.group_key)
        )
        return BillingResponse(
            month=month,
            currency=plans.currency if plans is not None else business.currency,
            business_timezone=plans.business_timezone if plans is not None else business.timezone,
            bookings=bookings,
            bills=[self._bill_response(bill) for bill in bills],
            carryovers=self.ledger.available_before(month),
        )

    def generate(self, month: str, request: GenerateChargesRequest) -> BillingResponse:
        roots = self._roots(month)
        charges = self._charges_by_participant()
        awaiting = self._awaiting_replies(roots)
        pending = [
            row
            for row in roots
            if row.participant.id not in charges and row.participant.id not in awaiting
        ]
        # Price the entire batch before adding financial records; a missing fee is never zero.
        prices = {
            row.participant.id: self._price(row, roots, charges, request.include_court_costs)
            for row in pending
        }
        changed_bills: dict[str, BillRecord] = {}
        for source in pending:
            participant, lesson = source.participant, source.lesson
            price = prices[participant.id]
            bill = self._bill_for_booking(source)
            changed_bills[bill.id] = bill
            self.session.add(
                ChargeRecord(
                    id=str(uuid4()),
                    business_id=self.business_id,
                    bill_id=bill.id,
                    participant_id=participant.id,
                    lesson_id=lesson.id,
                    lesson_title=lesson.title,
                    starts_at=lesson.starts_at,
                    amount_minor=ChargePricing.checked(price.fee + price.court),
                    fee_amount_minor=price.fee,
                    court_amount_minor=price.court,
                    fee_scope=participant.fee_scope,
                    split_count=price.split_count,
                )
            )
        for bill in changed_bills.values():
            bill.version += 1
        self.session.flush()
        self._apply_monthly_carryovers(month)
        response = self.read(month)
        for bill_response in response.bills:
            ChargePricing.checked(bill_response.total_minor)
        self.commit()
        return response

    def _apply_monthly_carryovers(self, month: str) -> None:
        carryovers = [row for row in self.ledger.available_before(month) if row.apply_on_prepare]
        if not carryovers:
            return
        monthly_bills = self.session.scalars(
            select(BillRecord).where(
                BillRecord.business_id == self.business_id,
                BillRecord.month == month,
                BillRecord.billing_frequency == BillingFrequency.MONTHLY.value,
            )
        )
        by_student_currency = {(bill.student_id, bill.currency): bill for bill in monthly_bills}
        for carryover in carryovers:
            bill = by_student_currency.get((carryover.student_id, carryover.currency))
            if bill is None:
                continue
            entitlement = self.session.get(
                LessonEntitlementRecord, (carryover.id, self.business_id)
            )
            if entitlement is None:
                raise CatalogNotFound("Missed-lesson decision not found.")
            self.try_apply_carryover(entitlement, bill, "Included when preparing monthly bills.")

    def try_apply_carryover(
        self, entitlement: LessonEntitlementRecord, bill: BillRecord, note: str
    ) -> bool:
        detail = self._bill_response(bill)
        if detail.balance_minor < entitlement.amount_minor:
            return False
        for allocation in self._allocations(detail, entitlement.amount_minor):
            self.session.add(
                CreditAllocationRecord(
                    id=str(uuid4()),
                    business_id=self.business_id,
                    entitlement_id=entitlement.id,
                    charge_id=allocation.charge_id,
                    amount_minor=allocation.amount_minor,
                    is_active=True,
                )
            )
        entitlement.status = EntitlementStatus.CREDIT_APPLIED.value
        entitlement.target_bill_id = bill.id
        entitlement.version += 1
        bill.version += 1
        self.ledger.record_event(entitlement, "credit_applied", note, self.actor_id)
        self.session.flush()
        return True

    def override(self, participant_id: str, request: BookingBillingRequest) -> BillingResponse:
        participant = self.session.get(LessonParticipantRecord, (participant_id, self.business_id))
        if participant is None:
            raise CatalogNotFound("Booking not found.")
        root_id = participant.root_participant_id or participant.id
        root = self.session.get(LessonParticipantRecord, (root_id, self.business_id))
        if root is None:
            raise CatalogNotFound("Original booking not found.")
        lesson = self.session.get(LessonRecord, (root.lesson_id, self.business_id))
        if lesson is None or lesson.monthly_plan_id is None:
            raise CatalogConflict("This booking has no confirmed monthly plan.")
        plan = self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
        if plan is None or root.id not in {row.participant.id for row in self._roots(plan.month)}:
            raise CatalogConflict("Only included bookings in confirmed plans can be billed.")
        if lesson.attendance_version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        if root.id in self._charges_by_participant():
            raise CatalogConflict("Generated charges keep their saved fee and billing preference.")
        chain = self.session.scalars(
            select(LessonParticipantRecord).where(
                LessonParticipantRecord.business_id == self.business_id,
                or_(
                    LessonParticipantRecord.id == root_id,
                    LessonParticipantRecord.root_participant_id == root_id,
                ),
            )
        )
        changed_lessons: set[str] = set()
        for row in chain:
            row.billing_frequency = request.billing_frequency.value
            if request.fee_amount_minor is not None:
                row.fee_amount_minor = request.fee_amount_minor
                row.fee_unit = RateUnit.LESSON.value
                row.fee_scope = FeeScope.STUDENT.value
            changed_lessons.add(row.lesson_id)
        changed_plans: dict[str, MonthlyPlanRecord] = {}
        for lesson_id in changed_lessons:
            changed = self.session.get(LessonRecord, (lesson_id, self.business_id))
            if changed is not None:
                changed.attendance_version += 1
                if changed.monthly_plan_id is not None:
                    changed_plan = self.session.get(
                        MonthlyPlanRecord, (changed.monthly_plan_id, self.business_id)
                    )
                    if changed_plan is not None:
                        changed_plans[changed_plan.id] = changed_plan
        for changed_plan in changed_plans.values():
            changed_plan.version += 1
        self.session.flush()
        response = self.read(plan.month)
        self.commit()
        return response

    def settle(self, bill_id: str, request: SettlementRequest) -> BillResponse:
        return self._receive(bill_id, request, "settle")

    def receipt(self, bill_id: str, request: ReceiptRequest) -> BillResponse:
        return self._receive(bill_id, request, "receipt")

    def _receive(
        self, bill_id: str, request: SettlementRequest | ReceiptRequest, operation: str
    ) -> BillResponse:
        bill = self.session.get(BillRecord, (bill_id, self.business_id))
        if bill is None:
            raise CatalogNotFound("Bill not found.")
        fingerprint = hashlib.sha256(
            json.dumps(
                {"bill_id": bill_id, "operation": operation, **request.model_dump(mode="json")},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        previous = self.session.get(BillingRequestRecord, (self.business_id, request.request_key))
        if previous is not None:
            if previous.fingerprint != fingerprint:
                raise CatalogConflict("This request key was already used for a different payment.")
            return self._bill_response(bill)
        if bill.version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        before = self._bill_response(bill)
        amount = (
            request.amount_minor if isinstance(request, ReceiptRequest) else before.balance_minor
        )
        if amount > before.balance_minor:
            raise CatalogConflict("The amount received exceeds this bill's outstanding balance.")
        allocations = self._allocations(before, amount, request)
        if amount:
            receipt = ReceiptRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                bill_id=bill.id,
                request_key=request.request_key,
                amount_minor=amount,
                note=request.note if isinstance(request, ReceiptRequest) else "",
            )
            self.session.add(receipt)
            self.session.flush()
            for allocation in allocations:
                self.session.add(
                    ReceiptAllocationRecord(
                        business_id=self.business_id,
                        receipt_id=receipt.id,
                        charge_id=allocation.charge_id,
                        amount_minor=allocation.amount_minor,
                    )
                )
            bill.version += 1
        # Keep even a zero-balance settlement key, so a retry cannot pay later additions.
        self.session.add(
            BillingRequestRecord(
                business_id=self.business_id,
                request_key=request.request_key,
                bill_id=bill.id,
                fingerprint=fingerprint,
            )
        )
        self.session.flush()
        response = self._bill_response(bill)
        self.commit()
        return response

    @staticmethod
    def _allocations(
        bill: BillResponse, amount: int, request: SettlementRequest | ReceiptRequest | None = None
    ) -> list[Allocation]:
        if isinstance(request, ReceiptRequest) and request.allocations is not None:
            balances = {charge.id: charge.balance_minor for charge in bill.charges}
            for allocation in request.allocations:
                if allocation.charge_id not in balances:
                    raise CatalogConflict("Choose charges belonging to this bill.")
                if allocation.amount_minor > balances[allocation.charge_id]:
                    raise CatalogConflict("An allocation exceeds its charge's outstanding balance.")
            return request.allocations
        remaining = amount
        allocations: list[Allocation] = []
        for charge in bill.charges:
            allocated = min(remaining, charge.balance_minor)
            if allocated:
                allocations.append(Allocation(charge_id=charge.id, amount_minor=allocated))
                remaining -= allocated
        return allocations

    def _roots(self, month: str) -> list[BookingSource]:
        PlanningMonth.parse(month)
        rows = self.session.execute(
            select(LessonParticipantRecord, LessonRecord, MonthlyPlanRecord)
            .join(
                LessonRecord,
                (LessonRecord.id == LessonParticipantRecord.lesson_id)
                & (LessonRecord.business_id == LessonParticipantRecord.business_id),
            )
            .join(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonParticipantRecord.business_id == self.business_id,
                LessonParticipantRecord.root_participant_id.is_(None),
                LessonParticipantRecord.cancelled_before_billing.is_(False),
                LessonParticipantRecord.source_active.is_(True),
                or_(
                    LessonParticipantRecord.included.is_(True),
                    LessonParticipantRecord.operational_added.is_(True),
                ),
                or_(
                    and_(LessonRecord.source_active.is_(True), LessonRecord.is_closed.is_(False)),
                    and_(
                        LessonParticipantRecord.booking_status == "moved",
                        select(LessonChangeRecord.lesson_id)
                        .where(
                            LessonChangeRecord.business_id == self.business_id,
                            LessonChangeRecord.lesson_id == LessonRecord.id,
                        )
                        .exists(),
                    ),
                ),
                or_(
                    MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value,
                    LessonRecord.is_one_off.is_(True),
                ),
                MonthlyPlanRecord.month == month,
            )
            .order_by(
                LessonRecord.starts_at,
                LessonParticipantRecord.student_name,
                LessonParticipantRecord.id,
            )
        )
        return [BookingSource(participant, lesson, plan) for participant, lesson, plan in rows]

    @staticmethod
    def _awaiting_replies(roots: list[BookingSource]) -> set[str]:
        awaiting = {row.participant.id for row in roots if row.awaiting_student_reply}
        # Freeze a shared fee only after its entire group has replied; otherwise early
        # charges would permanently set a split before the final participants are known.
        waiting_shared_lessons = {
            row.lesson.id
            for row in roots
            if row.participant.id in awaiting and row.participant.fee_scope == FeeScope.LESSON.value
        }
        return awaiting | {
            row.participant.id
            for row in roots
            if row.lesson.id in waiting_shared_lessons
            and row.participant.fee_scope == FeeScope.LESSON.value
        }

    def _charges_by_participant(self) -> dict[str, ChargeRecord]:
        return {
            row.participant_id: row
            for row in self.session.scalars(
                select(ChargeRecord).where(ChargeRecord.business_id == self.business_id)
            )
        }

    def _price(
        self,
        source: BookingSource,
        roots: list[BookingSource],
        charges: dict[str, ChargeRecord],
        include_court_costs: bool,
    ) -> PricedBooking:
        participant = source.participant
        if participant.fee_amount_minor is None:
            raise CatalogConflict("Set an explicit booking fee before generating charges.")
        fee = ChargePricing.amount(
            participant.fee_amount_minor, participant.fee_unit, participant.fee_duration_minutes
        )
        if participant.fee_scope == FeeScope.STUDENT.value:
            return PricedBooking(fee, 0, 1)
        group = sorted(
            [
                row.participant
                for row in roots
                if row.lesson.id == source.lesson.id
                and row.participant.fee_scope == FeeScope.LESSON.value
            ],
            key=lambda row: row.id,
        )
        if any(row.id in charges for row in group):
            raise CatalogConflict("Shared fees are already generated; use an explicit booking fee.")
        terms = {
            (row.fee_amount_minor, row.fee_unit, row.fee_currency, row.fee_duration_minutes)
            for row in group
        }
        if len(terms) != 1:
            raise CatalogConflict("Shared lesson fees differ. Set explicit booking fees first.")
        court = self._court_cost(source.lesson) if include_court_costs else 0
        total = ChargePricing.checked(fee + court)
        index = next(index for index, row in enumerate(group) if row.id == participant.id)
        fee_share = ChargePricing.share(fee, len(group), index)
        total_share = ChargePricing.share(total, len(group), index)
        return PricedBooking(fee_share, total_share - fee_share, len(group))

    def _court_cost(self, lesson: LessonRecord) -> int:
        courts = list(
            self.session.scalars(
                select(LessonResourceRecord).where(
                    LessonResourceRecord.business_id == self.business_id,
                    LessonResourceRecord.lesson_id == lesson.id,
                    LessonResourceRecord.court_id.is_not(None),
                    LessonResourceRecord.status == "confirmed",
                )
            )
        )
        if not courts:
            raise CatalogConflict("Confirm courts before including their costs in shared fees.")
        total = 0
        duration = int((lesson.ends_at - lesson.starts_at).total_seconds() // 60)
        for court in courts:
            rate = court.override_amount_minor
            unit = court.override_unit
            if unit is None:
                rate, unit = court.rate_amount_minor, court.rate_unit
            if rate is None:
                raise CatalogConflict("Set a known rate for every confirmed court before billing.")
            total += ChargePricing.amount(rate, unit or court.rate_unit, duration)
        return ChargePricing.checked(total)

    def _bill_for_booking(self, source: BookingSource) -> BillRecord:
        participant = source.participant
        group_key = (
            f"monthly:{participant.student_id}:{source.plan.month}:{participant.fee_currency}"
            if participant.billing_frequency == BillingFrequency.MONTHLY.value
            else f"after_lesson:{participant.id}"
        )
        bill = self.session.scalar(
            select(BillRecord).where(
                BillRecord.business_id == self.business_id,
                BillRecord.group_key == group_key,
            )
        )
        if bill is None:
            bill = BillRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                group_key=group_key,
                student_id=participant.student_id,
                student_name=participant.student_name,
                month=source.plan.month,
                billing_frequency=participant.billing_frequency,
                currency=participant.fee_currency,
                version=1,
            )
            self.session.add(bill)
            self.session.flush()
        return bill

    def _bill_response(self, bill: BillRecord) -> BillResponse:
        charges = list(
            self.session.scalars(
                select(ChargeRecord)
                .where(
                    ChargeRecord.business_id == self.business_id,
                    ChargeRecord.bill_id == bill.id,
                )
                .order_by(ChargeRecord.starts_at, ChargeRecord.id)
            )
        )
        receipts = list(
            self.session.scalars(
                select(ReceiptRecord)
                .where(
                    ReceiptRecord.business_id == self.business_id,
                    ReceiptRecord.bill_id == bill.id,
                )
                .order_by(ReceiptRecord.created_at, ReceiptRecord.id)
            )
        )
        allocations = list(
            self.session.scalars(
                select(ReceiptAllocationRecord)
                .where(
                    ReceiptAllocationRecord.business_id == self.business_id,
                    ReceiptAllocationRecord.charge_id.in_([row.id for row in charges]),
                )
                .order_by(ReceiptAllocationRecord.charge_id)
            )
        )
        paid_by_charge: dict[str, int] = {}
        by_receipt: dict[str, list[Allocation]] = {}
        for row in allocations:
            paid_by_charge[row.charge_id] = paid_by_charge.get(row.charge_id, 0) + row.amount_minor
            by_receipt.setdefault(row.receipt_id, []).append(Allocation.model_validate(row))
        total = sum(row.amount_minor for row in charges)
        received = sum(row.amount_minor for row in receipts)
        waivers, credits = self.ledger.adjustments()
        waived = sum(waivers.get(row.id, 0) for row in charges)
        credited = sum(credits.get(row.id, 0) for row in charges)
        return BillResponse(
            id=bill.id,
            student_id=bill.student_id,
            student_name=bill.student_name,
            month=bill.month,
            billing_frequency=BillingFrequency(bill.billing_frequency),
            currency=bill.currency,
            version=bill.version,
            total_minor=total,
            received_minor=received,
            waived_minor=waived,
            credited_minor=credited,
            balance_minor=total - received - waived - credited,
            applied_carryovers=self.ledger.applied_to(bill.id) if credited else [],
            charges=[
                ChargeResponse(
                    id=row.id,
                    participant_id=row.participant_id,
                    lesson_id=row.lesson_id,
                    lesson_title=row.lesson_title,
                    starts_at=row.starts_at,
                    amount_minor=row.amount_minor,
                    fee_amount_minor=row.fee_amount_minor,
                    court_amount_minor=row.court_amount_minor,
                    received_minor=paid_by_charge.get(row.id, 0),
                    waived_minor=waivers.get(row.id, 0),
                    credited_minor=credits.get(row.id, 0),
                    balance_minor=(
                        row.amount_minor
                        - paid_by_charge.get(row.id, 0)
                        - waivers.get(row.id, 0)
                        - credits.get(row.id, 0)
                    ),
                )
                for row in charges
            ],
            receipts=[
                ReceiptResponse(
                    id=row.id,
                    request_key=row.request_key,
                    amount_minor=row.amount_minor,
                    note=row.note,
                    created_at=row.created_at,
                    allocations=by_receipt.get(row.id, []),
                )
                for row in receipts
            ],
        )
