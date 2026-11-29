from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.persistence.models import CreditAllocationRecord, LessonEntitlementRecord
from shuttle_scholar.reconciliation.domain import EntitlementStatus


class ReconciliationLedger:
    def __init__(self, session: Session, business_id: str) -> None:
        self.session = session
        self.business_id = business_id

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
