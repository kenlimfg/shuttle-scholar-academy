from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.persistence.models import (
    CreditAllocationRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
)
from shuttle_scholar.reconciliation.domain import EntitlementStatus
from shuttle_scholar.reconciliation.schemas import AvailableCarryover


class ReconciliationLedger:
    def __init__(self, session: Session, business_id: str) -> None:
        self.session = session
        self.business_id = business_id

    def available_before(self, month: str) -> list[AvailableCarryover]:
        rows = self.session.execute(
            select(
                LessonEntitlementRecord,
                LessonParticipantRecord,
                LessonRecord,
                MonthlyPlanRecord.month,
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
            .where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.status == EntitlementStatus.AVAILABLE.value,
                MonthlyPlanRecord.month < month,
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
                starts_at=lesson.starts_at,
                amount_minor=entry.amount_minor,
                currency=entry.currency,
            )
            for entry, participant, lesson, source_month in rows
        ]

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
