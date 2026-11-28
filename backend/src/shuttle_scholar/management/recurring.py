from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.management.schemas import RecurringSlotFields, RecurringSlotUpdate
from shuttle_scholar.persistence.models import (
    ClassTypeRecord,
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
        self._set_fields(record, fields)
        self.commit(record)
        return record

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
