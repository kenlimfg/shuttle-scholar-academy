from uuid import uuid4

from sqlalchemy import ColumnElement, Integer, literal_column, select
from sqlalchemy.orm import Session

from shuttle_scholar.persistence.models import (
    BillRecord,
    ChargeRecord,
    CreditAllocationRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    ReconciliationEventRecord,
)
from shuttle_scholar.reconciliation.domain import EntitlementStatus
from shuttle_scholar.reconciliation.schemas import AvailableCarryover

# SQLite assigns increasing rowids to this append-only audit log. A local clock
# correction can reorder timestamps, but it must never reorder financial decisions.
EVENT_APPEND_ORDER = literal_column("reconciliation_events.rowid", Integer)


class ReconciliationLedger:
    def __init__(self, session: Session, business_id: str) -> None:
        self.session = session
        self.business_id = business_id

    def available_before(self, month: str) -> list[AvailableCarryover]:
        return self._carryovers(EntitlementStatus.AVAILABLE, MonthlyPlanRecord.month < month)

    def applied_to(self, bill_id: str) -> list[AvailableCarryover]:
        return self._carryovers(
            EntitlementStatus.CREDIT_APPLIED, LessonEntitlementRecord.target_bill_id == bill_id
        )

    def _carryovers(
        self, status: EntitlementStatus, criterion: ColumnElement[bool]
    ) -> list[AvailableCarryover]:
        # Undoing a cancelled class's deduction leaves its benefit available for a new choice.
        # The reversal must not trigger the same deduction again on the next preparation.
        latest_action: ColumnElement[str] = (
            select(ReconciliationEventRecord.action)
            .where(
                ReconciliationEventRecord.business_id == LessonEntitlementRecord.business_id,
                ReconciliationEventRecord.entitlement_id == LessonEntitlementRecord.id,
            )
            .order_by(EVENT_APPEND_ORDER.desc())
            .limit(1)
            .scalar_subquery()
        )
        rows = self.session.execute(
            select(
                LessonEntitlementRecord,
                LessonParticipantRecord,
                LessonRecord,
                MonthlyPlanRecord.month,
                BillRecord.month,
                latest_action,
            )
            .join(
                LessonParticipantRecord,
                (LessonParticipantRecord.id == LessonEntitlementRecord.participant_id)
                & (LessonParticipantRecord.business_id == LessonEntitlementRecord.business_id),
            )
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
            .join(
                ChargeRecord,
                (ChargeRecord.id == LessonEntitlementRecord.charge_id)
                & (ChargeRecord.business_id == LessonEntitlementRecord.business_id),
            )
            .join(
                BillRecord,
                (BillRecord.id == ChargeRecord.bill_id)
                & (BillRecord.business_id == ChargeRecord.business_id),
            )
            .where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.status == status.value,
                criterion,
            )
            .order_by(
                LessonParticipantRecord.student_name,
                LessonRecord.starts_at,
                LessonEntitlementRecord.id,
            )
        )
        return [
            AvailableCarryover(
                id=entry.id,
                version=entry.version,
                student_id=participant.student_id,
                student_name=participant.student_name,
                lesson_title=lesson.title,
                source_month=source_month,
                original_bill_month=original_bill_month,
                starts_at=lesson.starts_at,
                amount_minor=entry.amount_minor,
                currency=entry.currency,
                apply_on_prepare=(
                    status == EntitlementStatus.AVAILABLE
                    and participant.advance_notice
                    and action == "approved_paid"
                ),
            )
            for entry, participant, lesson, source_month, original_bill_month, action in rows
        ]

    def record_event(
        self, entitlement: LessonEntitlementRecord, action: str, note: str, actor_id: str
    ) -> None:
        self.session.add(
            ReconciliationEventRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                entitlement_id=entitlement.id,
                action=action,
                note=note,
                actor_id=actor_id,
                replacement_participant_id=entitlement.replacement_participant_id,
                target_bill_id=entitlement.target_bill_id,
            )
        )

    def adjustments(self) -> tuple[dict[str, int], dict[str, int]]:
        waivers = {
            row.charge_id: row.waived_minor
            for row in self.session.scalars(
                select(LessonEntitlementRecord).where(
                    LessonEntitlementRecord.business_id == self.business_id,
                    LessonEntitlementRecord.status == EntitlementStatus.CANCELLED_UNPAID.value,
                )
            )
        }
        credits: dict[str, int] = {}
        allocations = self.session.scalars(
            select(CreditAllocationRecord)
            .join(
                LessonEntitlementRecord,
                (LessonEntitlementRecord.id == CreditAllocationRecord.entitlement_id)
                & (LessonEntitlementRecord.business_id == CreditAllocationRecord.business_id),
            )
            .where(
                CreditAllocationRecord.business_id == self.business_id,
                CreditAllocationRecord.is_active.is_(True),
                LessonEntitlementRecord.status == EntitlementStatus.CREDIT_APPLIED.value,
            )
        )
        for row in allocations:
            credits[row.charge_id] = credits.get(row.charge_id, 0) + row.amount_minor
        return waivers, credits
