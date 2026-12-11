import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, StaleCatalogVersion
from shuttle_scholar.persistence.models import LessonRecord, MonthlyPlanRecord
from shuttle_scholar.persistence.reporting_models import ExpenseRecord
from shuttle_scholar.planning.domain import PlanningMonth
from shuttle_scholar.reporting.schemas import (
    ExpenseCreate,
    ExpenseResponse,
    ExpenseReverse,
    ExpenseUpdate,
)


class ExpenseService(OwnerCatalogAccess):
    def create(self, request: ExpenseCreate) -> ExpenseResponse:
        PlanningMonth.parse(request.month)
        fingerprint = hashlib.sha256(
            json.dumps(request.model_dump(), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        previous = self.session.scalar(
            select(ExpenseRecord).where(
                ExpenseRecord.business_id == self.business_id,
                ExpenseRecord.request_key == request.request_key,
            )
        )
        if previous is not None:
            if previous.fingerprint != fingerprint:
                raise CatalogConflict("This request key was already used for a different expense.")
            return ExpenseResponse.model_validate(previous)
        currency = self.currency
        if request.lesson_id is not None:
            lesson = self.session.get(LessonRecord, (request.lesson_id, self.business_id))
            if lesson is None:
                raise CatalogNotFound("Lesson not found.")
            plan = (
                self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
                if lesson.monthly_plan_id is not None
                else None
            )
            if plan is None or plan.month != request.month:
                raise CatalogConflict("Choose a lesson in this expense's month.")
            if plan.status != "confirmed" and not lesson.is_one_off:
                raise CatalogConflict("Confirm the monthly plan before recording lesson expenses.")
            if not lesson.source_active or lesson.is_closed:
                raise CatalogConflict("Choose an active, open lesson for this expense.")
            currency = plan.currency
        record = ExpenseRecord(
            id=str(uuid4()),
            business_id=self.business_id,
            fingerprint=fingerprint,
            currency=currency,
            **request.model_dump(),
        )
        self.session.add(record)
        self.commit()
        return ExpenseResponse.model_validate(record)

    def update(self, expense_id: str, request: ExpenseUpdate) -> ExpenseResponse:
        record = self._editable(expense_id, request.version)
        record.description = request.description
        record.amount_minor = request.amount_minor
        return self._save(record)

    def reverse(self, expense_id: str, request: ExpenseReverse) -> ExpenseResponse:
        record = self._editable(expense_id, request.version)
        record.is_reversed = True
        return self._save(record)

    def _editable(self, expense_id: str, version: int) -> ExpenseRecord:
        record = self.session.get(ExpenseRecord, (expense_id, self.business_id))
        if record is None:
            raise CatalogNotFound("Expense not found.")
        if record.version != version:
            raise StaleCatalogVersion(STALE_RECORD)
        if record.is_reversed:
            raise CatalogConflict("Reversed expenses are retained and cannot be changed.")
        return record

    def _save(self, record: ExpenseRecord) -> ExpenseResponse:
        record.version += 1
        record.updated_at = datetime.now(UTC)
        self.commit()
        return ExpenseResponse.model_validate(record)
