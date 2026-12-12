from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.management.schemas import RecurringSlotFields, RecurringSlotUpdate
from shuttle_scholar.persistence.models import (
    ClassTypeRecord,
    CoachRecord,
    RecurringSlotCoachRecord,
    RecurringSlotRecord,
    StudentEnrolmentRecord,
    StudentRecord,
    VenueRecord,
)


class RecurringSlotService(OwnerCatalogAccess):
    def list_slots(self, include_inactive: bool) -> list[RecurringSlotRecord]:
        return self.records(RecurringSlotRecord, include_inactive)

    def get_slot(self, record_id: str) -> RecurringSlotRecord:
        return self.record(RecurringSlotRecord, record_id)

    def create_slot(self, fields: RecurringSlotFields) -> RecurringSlotRecord:
        self.reference(ClassTypeRecord, fields.class_type_id)
        if fields.venue_id is not None:
            self.reference(VenueRecord, fields.venue_id)
        record = RecurringSlotRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_fields(record, fields)
        self._set_coaches(record, fields.usual_coach_ids, retain_inactive=False)
        self.session.add(record)
        self.commit()
        return record

    def update_slot(self, record_id: str, fields: RecurringSlotUpdate) -> RecurringSlotRecord:
        record = self.get_slot(record_id)
        self.check_version(record, fields.version)
        restoring = fields.is_active and not record.is_active
        self.reference(
            ClassTypeRecord,
            fields.class_type_id,
            allow_inactive=fields.class_type_id == record.class_type_id and not restoring,
        )
        if fields.venue_id is not None:
            self.reference(
                VenueRecord,
                fields.venue_id,
                allow_inactive=fields.venue_id == record.venue_id and not restoring,
            )
        if record.is_active and not fields.is_active:
            dependant = self.session.scalar(
                select(StudentEnrolmentRecord.student_id)
                .join(
                    StudentRecord,
                    (StudentRecord.id == StudentEnrolmentRecord.student_id)
                    & (StudentRecord.business_id == StudentEnrolmentRecord.business_id),
                )
                .where(
                    StudentEnrolmentRecord.business_id == self.business_id,
                    StudentEnrolmentRecord.recurring_slot_id == record.id,
                    StudentEnrolmentRecord.is_active.is_(True),
                    StudentRecord.is_active.is_(True),
                )
                .limit(1)
            )
            if dependant is not None:
                raise CatalogConflict("Active students still use this recurring slot.")
        if "usual_coach_ids" in fields.model_fields_set or restoring:
            coach_ids = (
                fields.usual_coach_ids
                if "usual_coach_ids" in fields.model_fields_set
                else record.usual_coach_ids
            )
            self._set_coaches(record, coach_ids, retain_inactive=not fields.is_active)
        self._set_fields(record, fields)
        self.commit(record)
        return record

    def _set_coaches(
        self, record: RecurringSlotRecord, coach_ids: list[str], *, retain_inactive: bool
    ) -> None:
        existing = {link.coach_id: link for link in record.usual_coaches}
        for coach_id in coach_ids:
            self.reference(
                CoachRecord, coach_id, allow_inactive=retain_inactive and coach_id in existing
            )
        record.usual_coaches = [
            existing.get(coach_id)
            or RecurringSlotCoachRecord(
                business_id=self.business_id, recurring_slot_id=record.id, coach_id=coach_id
            )
            for coach_id in coach_ids
        ]

    @staticmethod
    def _set_fields(record: RecurringSlotRecord, fields: RecurringSlotFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.class_type_id = fields.class_type_id
        record.venue_id = fields.venue_id
        record.weekday = fields.weekday
        record.start_time = fields.start_time
        record.duration_minutes = fields.duration_minutes
        record.notes = fields.notes
