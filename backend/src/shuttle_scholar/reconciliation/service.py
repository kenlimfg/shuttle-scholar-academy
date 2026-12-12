from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus, ParticipationKind
from shuttle_scholar.attendance.schemas import AttendanceResponse, MoveRequest, RosterRequest
from shuttle_scholar.attendance.service import AttendanceService
from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.billing.schemas import BillResponse, ChargeResponse
from shuttle_scholar.billing.service import BillingService
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, StaleCatalogVersion
from shuttle_scholar.persistence.models import (
    BillRecord,
    BusinessRecord,
    ChargeRecord,
    CreditAllocationRecord,
    LessonChangeRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    ParticipantMoveRecord,
    ReconciliationEventRecord,
)
from shuttle_scholar.planning.domain import LessonClock
from shuttle_scholar.reconciliation.domain import EntitlementStatus
from shuttle_scholar.reconciliation.schemas import (
    AdvanceNoticeOptions,
    AdvanceNoticeRequest,
    ApprovalRequest,
    CreditRequest,
    EntitlementResponse,
    MakeupRequest,
    ReconciliationCandidate,
    ReconciliationEvent,
    ReconciliationRequest,
    ReconciliationResponse,
)


class ReconciliationService(OwnerCatalogAccess):
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        super().__init__(session, identity)
        self.actor_id = identity.user.id
        self.attendance = AttendanceService(session, identity)
        self.billing = BillingService(session, identity)

    def read(self, month: str) -> ReconciliationResponse:
        lessons = self.attendance.list_lessons(month)
        entitlements = list(
            self.session.scalars(
                select(LessonEntitlementRecord)
                .where(LessonEntitlementRecord.business_id == self.business_id)
                .order_by(LessonEntitlementRecord.id)
            )
        )
        active_charges = {
            row.charge_id for row in entitlements if row.status != EntitlementStatus.REVERSED
        }
        charges = {
            row.participant_id: row
            for row in self.session.scalars(
                select(ChargeRecord).where(ChargeRecord.business_id == self.business_id)
            )
        }
        candidates: list[ReconciliationCandidate] = []
        for lesson in lessons:
            roster = self.attendance.read(lesson.id)
            for participant in roster.participants:
                charge = charges.get(participant.root_participant_id)
                if (
                    not participant.effective_included
                    or participant.attendance_status != AttendanceStatus.ABSENT
                    or charge is None
                    or charge.id in active_charges
                ):
                    continue
                bill = self.billing.read_bill(charge.bill_id)
                payment = next(row for row in bill.charges if row.id == charge.id)
                candidates.append(
                    ReconciliationCandidate(
                        participant_id=participant.id,
                        lesson_id=lesson.id,
                        lesson_title=lesson.title,
                        starts_at=lesson.starts_at,
                        student_id=participant.student_id,
                        student_name=participant.student_name,
                        charge_id=charge.id,
                        amount_minor=charge.amount_minor,
                        received_minor=payment.received_minor,
                        currency=bill.currency,
                        version=roster.version,
                        bill_version=bill.version,
                    )
                )
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        return ReconciliationResponse(
            month=month,
            business_timezone=lessons[0].business_timezone if lessons else business.timezone,
            candidates=candidates,
            entitlements=[self._response(row) for row in entitlements],
        )

    def original_payment(
        self, participant: LessonParticipantRecord
    ) -> tuple[BillResponse, ChargeResponse] | None:
        root_id = participant.root_participant_id or participant.id
        charge = self.session.scalar(
            select(ChargeRecord).where(
                ChargeRecord.business_id == self.business_id, ChargeRecord.participant_id == root_id
            )
        )
        if charge is None:
            return None
        bill = self.billing.read_bill(charge.bill_id)
        return bill, next(item for item in bill.charges if item.id == charge.id)

    def _notice_roster(self, participant: LessonParticipantRecord) -> AttendanceResponse:
        roster = self.attendance.read(participant.lesson_id)
        row = next(item for item in roster.participants if item.id == participant.id)
        if not row.effective_included or row.attendance_status == AttendanceStatus.PRESENT:
            raise CatalogConflict("Choose an expected student who is not already marked present.")
        self.attendance.check_reconciliation(participant)
        return roster

    def _paid_for_rollover(self, payment: ChargeResponse) -> bool:
        if (
            not payment.amount_minor
            or payment.received_minor != payment.amount_minor
            or payment.credited_minor
        ):
            return False
        # A make-up (or its later move) retains the original paid charge, not a new credit.
        prior = self.session.scalar(
            select(LessonEntitlementRecord.id).where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.charge_id == payment.id,
                LessonEntitlementRecord.status != EntitlementStatus.REVERSED.value,
            )
        )
        return prior is None

    @staticmethod
    def _awaiting_initial_reply(
        participant: LessonParticipantRecord,
        payment: tuple[BillResponse, ChargeResponse] | None,
    ) -> bool:
        return (
            payment is None
            and participant.kind == ParticipationKind.REGULAR.value
            and not participant.reply_confirmed
            and not participant.operational_added
            and participant.root_participant_id is None
            and participant.attendance_status == AttendanceStatus.UNMARKED.value
            and not participant.attendance_note
        )

    def notice_options(self, participant_id: str) -> AdvanceNoticeOptions:
        participant = self._participant(participant_id)
        roster = self._notice_roster(participant)
        payment = self.original_payment(participant)
        if self._awaiting_initial_reply(participant, payment):
            local_date = roster.lesson.starts_at.astimezone(
                LessonClock(roster.lesson.business_timezone).timezone
            )
            return AdvanceNoticeOptions(
                version=roster.version,
                bill_version=None,
                can_carry_over=False,
                reply_month=f"{local_date.year:04d}-{local_date.month:02d}",
                payment_note=(
                    "Still awaiting this student's dates. "
                    "Exclude the date in the month plan so it won't be billed."
                ),
                lessons=[],
            )
        paid = payment is not None and self._paid_for_rollover(payment[1])
        if paid:
            note = "This lesson is fully paid. A replacement uses the same payment."
        elif payment is not None and 0 < payment[1].received_minor < payment[1].amount_minor:
            note = "Partly paid. Recording notice does not adjust the bill or create a credit."
        elif payment is None:
            note = (
                "This booking has not been billed. Recording notice releases the place "
                "but keeps the agreed fee eligible for billing."
            )
        else:
            note = (
                "No paid rollover available. Recording notice releases the place, not the charge."
            )
        return AdvanceNoticeOptions(
            version=roster.version,
            bill_version=payment[0].version if payment else None,
            can_carry_over=paid,
            payment_note=note,
            lessons=self.attendance.move_options(participant_id),
        )

    def record_notice(
        self, participant_id: str, request: AdvanceNoticeRequest
    ) -> AttendanceResponse:
        participant = self._participant(participant_id)
        roster = self._notice_roster(participant)
        payment = self.original_payment(participant)
        bill_version = payment[0].version if payment else None
        if request.version != roster.version or request.bill_version != bill_version:
            raise StaleCatalogVersion(STALE_RECORD)
        if self._awaiting_initial_reply(participant, payment):
            raise CatalogConflict("Review this student's dates in the month plan before billing.")
        paid = payment is not None and self._paid_for_rollover(payment[1])
        if request.carry_over != paid:
            raise CatalogConflict(
                "Review the current payment before recording the student's notice."
            )
        if request.carry_over and bill_version is not None:
            self.approve(
                participant_id,
                ApprovalRequest(version=roster.version, bill_version=bill_version),
                paid_notice=True,
            )
        else:
            participant.advance_notice = True
            self._touch_lessons([participant.lesson_id])
            self.commit()
        return self.attendance.read(participant.lesson_id)

    def restore_place(self, participant_id: str, request: RosterRequest) -> AttendanceResponse:
        participant = self._participant(participant_id)
        roster = self.attendance.read(participant.lesson_id)
        if request.version != roster.version:
            raise StaleCatalogVersion(STALE_RECORD)
        if not participant.advance_notice:
            raise CatalogConflict("This student has no advance notice to undo.")
        entitlement = self.session.scalar(
            select(LessonEntitlementRecord).where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.participant_id == participant.id,
                LessonEntitlementRecord.status != EntitlementStatus.REVERSED,
            )
        )
        if entitlement is None:
            participant.advance_notice = False
            self._touch_lessons([participant.lesson_id])
            self.commit()
        else:
            if entitlement.status != EntitlementStatus.AVAILABLE:
                raise CatalogConflict("This rollover has been used. Review it in Missed lessons.")
            self.reverse(entitlement.id, ReconciliationRequest(version=entitlement.version))
        return self.attendance.read(participant.lesson_id)

    def approve(
        self,
        participant_id: str,
        request: ApprovalRequest,
        *,
        paid_notice: bool = False,
        cancelled_class: bool = False,
    ) -> EntitlementResponse:
        participant = self._participant(participant_id)
        roster = self.attendance.read(participant.lesson_id)
        if roster.version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        current = next(row for row in roster.participants if row.id == participant.id)
        if (
            not current.effective_included and not (cancelled_class and participant.advance_notice)
        ) or (
            not paid_notice
            and not cancelled_class
            and current.attendance_status != AttendanceStatus.ABSENT
        ):
            raise CatalogConflict("Mark the current included booking absent before approving it.")
        charge = self.session.scalar(
            select(ChargeRecord).where(
                ChargeRecord.business_id == self.business_id,
                ChargeRecord.participant_id == current.root_participant_id,
            )
        )
        if charge is None:
            raise CatalogConflict("Generate the original booking's charge before reconciliation.")
        entitlement = self.session.scalar(
            select(LessonEntitlementRecord).where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.charge_id == charge.id,
            )
        )
        if entitlement is not None and entitlement.status != EntitlementStatus.REVERSED:
            raise CatalogConflict("This original booking already has a missed-lesson decision.")
        bill = self.billing.read_bill(charge.bill_id)
        if bill.version != request.bill_version:
            raise StaleCatalogVersion(STALE_RECORD)
        payment = next(row for row in bill.charges if row.id == charge.id)
        if payment.credited_minor:
            raise CatalogConflict("Reverse the incoming credit before reconciling this booking.")
        if 0 < payment.received_minor < charge.amount_minor:
            raise CatalogConflict("Settle the partially paid lesson before approving a credit.")
        paid = payment.received_minor > 0
        if paid_notice:
            if not self._paid_for_rollover(payment):
                raise CatalogConflict("A rollover requires a fully paid lesson.")
            participant.advance_notice = True
        if cancelled_class:
            participant.advance_notice = True
        if entitlement is None:
            entitlement = LessonEntitlementRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                charge_id=charge.id,
                participant_id=participant.id,
                student_id=participant.student_id,
                currency=bill.currency,
                version=1,
            )
            self.session.add(entitlement)
        else:
            entitlement.version += 1
        entitlement.participant_id = participant.id
        entitlement.status = (
            EntitlementStatus.AVAILABLE if paid else EntitlementStatus.CANCELLED_UNPAID
        ).value
        entitlement.amount_minor = payment.received_minor
        entitlement.waived_minor = 0 if paid else charge.amount_minor
        entitlement.replacement_participant_id = None
        entitlement.target_bill_id = None
        self._bill(charge.bill_id).version += 1
        self._touch_lessons([participant.lesson_id])
        return self._finish(
            entitlement,
            "approved_paid" if paid else "cancelled_unpaid",
            request.note,
            commit=not cancelled_class,
        )

    def makeup(self, entitlement_id: str, request: MakeupRequest) -> EntitlementResponse:
        entitlement = self._entitlement(entitlement_id, request.version)
        self._require_available(entitlement)
        source = self._participant(entitlement.participant_id)
        source_lesson = self._lesson(source.lesson_id)
        target_lesson = self._lesson(request.target_lesson_id)
        if target_lesson.starts_at <= source_lesson.starts_at:
            raise CatalogConflict("Choose a makeup after the missed lesson.")
        # The attendance move and entitlement consumption share the same transaction.
        entitlement.status = EntitlementStatus.MAKEUP.value
        source.advance_notice = False
        moved = self.attendance.move(
            source.id,
            MoveRequest(
                version=source_lesson.attendance_version,
                target_lesson_id=request.target_lesson_id,
                target_version=request.target_version,
            ),
            commit=False,
            makeup_source=source_lesson
            if self.session.get(LessonChangeRecord, (source_lesson.id, self.business_id))
            else None,
        )
        target = next(
            row for row in moved.target.participants if row.student_id == source.student_id
        )
        entitlement.replacement_participant_id = target.id
        entitlement.version += 1
        return self._finish(entitlement, "makeup", request.note)

    def apply_credit(self, entitlement_id: str, request: CreditRequest) -> EntitlementResponse:
        entitlement = self._entitlement(entitlement_id, request.version)
        self._require_available(entitlement)
        bill = self._bill(request.target_bill_id)
        if bill.version != request.bill_version:
            raise StaleCatalogVersion(STALE_RECORD)
        source = self._participant(entitlement.participant_id)
        lesson = self._lesson(source.lesson_id)
        plan = self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
        if plan is None:
            raise CatalogNotFound("Monthly plan not found.")
        if (
            bill.student_id != entitlement.student_id
            or bill.currency != entitlement.currency
            or bill.month <= plan.month
        ):
            raise CatalogConflict(
                "Choose this student's bill in the same currency in a later month."
            )
        detail = self.billing.read_bill(bill.id)
        if detail.balance_minor < entitlement.amount_minor:
            raise CatalogConflict("The later bill must have enough balance for the whole credit.")
        remaining = entitlement.amount_minor
        for charge in detail.charges:
            amount = min(remaining, charge.balance_minor)
            if amount:
                self.session.add(
                    CreditAllocationRecord(
                        id=str(uuid4()),
                        business_id=self.business_id,
                        entitlement_id=entitlement.id,
                        charge_id=charge.id,
                        amount_minor=amount,
                        is_active=True,
                    )
                )
                remaining -= amount
        entitlement.status = EntitlementStatus.CREDIT_APPLIED.value
        entitlement.target_bill_id = bill.id
        entitlement.version += 1
        bill.version += 1
        return self._finish(entitlement, "credit_applied", request.note)

    def reverse(self, entitlement_id: str, request: ReconciliationRequest) -> EntitlementResponse:
        entitlement = self._entitlement(entitlement_id, request.version)
        if entitlement.status == EntitlementStatus.REVERSED:
            raise CatalogConflict("This decision has already been reversed.")
        participant = self._participant(entitlement.participant_id)
        cancelled_class = (
            self.session.get(LessonChangeRecord, (participant.lesson_id, self.business_id))
            is not None
        )
        if cancelled_class and entitlement.status in (
            EntitlementStatus.AVAILABLE,
            EntitlementStatus.CANCELLED_UNPAID,
        ):
            raise CatalogConflict(
                "This class was cancelled. Its original place cannot be restored."
            )
        if entitlement.status == EntitlementStatus.MAKEUP:
            self._reverse_makeup(entitlement)
        if entitlement.status == EntitlementStatus.CREDIT_APPLIED:
            if entitlement.target_bill_id is not None:
                self._bill(entitlement.target_bill_id).version += 1
            for allocation in self.session.scalars(
                select(CreditAllocationRecord).where(
                    CreditAllocationRecord.business_id == self.business_id,
                    CreditAllocationRecord.entitlement_id == entitlement.id,
                    CreditAllocationRecord.is_active.is_(True),
                )
            ):
                allocation.is_active = False
        charge = self._charge(entitlement.charge_id)
        self._bill(charge.bill_id).version += 1
        participant.advance_notice = cancelled_class
        self._touch_lessons([participant.lesson_id])
        if cancelled_class:
            # Undo the use, not the paid benefit still owed for the cancelled class.
            entitlement.status = EntitlementStatus.AVAILABLE.value
            entitlement.target_bill_id = None
            entitlement.replacement_participant_id = None
        else:
            entitlement.status = EntitlementStatus.REVERSED.value
        entitlement.version += 1
        return self._finish(entitlement, "reversed", request.note)

    def _reverse_makeup(self, entitlement: LessonEntitlementRecord) -> None:
        if entitlement.replacement_participant_id is None:
            raise CatalogConflict("The makeup has no replacement booking.")
        target = self._participant(entitlement.replacement_participant_id)
        if (
            target.attendance_status != AttendanceStatus.UNMARKED
            or target.booking_status != BookingStatus.BOOKED
            or target.advance_notice
        ):
            raise CatalogConflict(
                "Correct the makeup attendance or later move before reversing it."
            )
        source = self._participant(entitlement.participant_id)
        move = self.session.get(ParticipantMoveRecord, (source.id, self.business_id))
        if move is None or move.target_participant_id != target.id:
            raise CatalogConflict("The makeup move has changed; reload its history.")
        self.session.delete(move)
        source.booking_status = BookingStatus.BOOKED.value
        target.included = False
        target.operational_added = False
        target.root_participant_id = None
        self._touch_lessons([source.lesson_id, target.lesson_id])

    def _touch_lessons(self, lesson_ids: list[str]) -> None:
        plans: dict[str, MonthlyPlanRecord] = {}
        for lesson_id in set(lesson_ids):
            lesson = self._lesson(lesson_id)
            lesson.attendance_version += 1
            lesson.resource_version += 1
            participants = self.session.scalars(
                select(LessonParticipantRecord).where(
                    LessonParticipantRecord.business_id == self.business_id,
                    LessonParticipantRecord.lesson_id == lesson_id,
                )
            )
            lesson.participant_count = (
                sum(
                    row.source_active
                    and not row.advance_notice
                    and (row.included or row.operational_added)
                    and row.booking_status == BookingStatus.BOOKED
                    for row in participants
                )
                if lesson.source_active and not lesson.is_closed
                else 0
            )
            if lesson.monthly_plan_id is not None:
                plan = self.session.get(
                    MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id)
                )
                if plan is not None:
                    plans[plan.id] = plan
        for plan in plans.values():
            plan.version += 1

    def _finish(
        self, entitlement: LessonEntitlementRecord, action: str, note: str, *, commit: bool = True
    ) -> EntitlementResponse:
        self.session.flush()
        self.session.add(
            ReconciliationEventRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                entitlement_id=entitlement.id,
                action=action,
                note=note,
                actor_id=self.actor_id,
                replacement_participant_id=entitlement.replacement_participant_id,
                target_bill_id=entitlement.target_bill_id,
            )
        )
        self.session.flush()
        result = self._response(entitlement)
        if commit:
            self.commit()
        return result

    def _entitlement(self, entitlement_id: str, version: int) -> LessonEntitlementRecord:
        row = self.session.get(LessonEntitlementRecord, (entitlement_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Missed-lesson decision not found.")
        if row.version != version:
            raise StaleCatalogVersion(STALE_RECORD)
        return row

    @staticmethod
    def _require_available(entitlement: LessonEntitlementRecord) -> None:
        if entitlement.status != EntitlementStatus.AVAILABLE:
            raise CatalogConflict("This entitlement has already been used or reversed.")

    def _participant(self, participant_id: str) -> LessonParticipantRecord:
        row = self.session.get(LessonParticipantRecord, (participant_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Booking not found.")
        return row

    def _lesson(self, lesson_id: str) -> LessonRecord:
        row = self.session.get(LessonRecord, (lesson_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Lesson not found.")
        return row

    def _bill(self, bill_id: str) -> BillRecord:
        row = self.session.get(BillRecord, (bill_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Bill not found.")
        return row

    def _charge(self, charge_id: str) -> ChargeRecord:
        row = self.session.get(ChargeRecord, (charge_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Charge not found.")
        return row

    def _response(self, row: LessonEntitlementRecord) -> EntitlementResponse:
        participant = self._participant(row.participant_id)
        lesson = self._lesson(participant.lesson_id)
        events = self.session.scalars(
            select(ReconciliationEventRecord)
            .where(
                ReconciliationEventRecord.business_id == self.business_id,
                ReconciliationEventRecord.entitlement_id == row.id,
            )
            .order_by(ReconciliationEventRecord.created_at, ReconciliationEventRecord.id)
        )
        return EntitlementResponse(
            id=row.id,
            participant_id=row.participant_id,
            charge_id=row.charge_id,
            student_id=row.student_id,
            student_name=participant.student_name,
            lesson_id=lesson.id,
            lesson_title=lesson.title,
            starts_at=lesson.starts_at,
            currency=row.currency,
            amount_minor=row.amount_minor,
            waived_minor=row.waived_minor,
            status=EntitlementStatus(row.status),
            version=row.version,
            replacement_participant_id=row.replacement_participant_id,
            target_bill_id=row.target_bill_id,
            events=[ReconciliationEvent.model_validate(event) for event in events],
        )
