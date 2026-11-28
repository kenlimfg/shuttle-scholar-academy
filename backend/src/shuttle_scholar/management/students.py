from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.schemas import StudentFields, StudentUpdate
from shuttle_scholar.persistence.models import (
    RecurringSlotRecord,
    StudentEnrolmentRecord,
    StudentRecord,
)


class StudentService(OwnerCatalogAccess):
    def list_students(self, include_inactive: bool) -> list[StudentRecord]:
        return self.records(StudentRecord, include_inactive)

    def get_student(self, record_id: str) -> StudentRecord:
        return self.record(StudentRecord, record_id)

    def slot_ids(self, record_id: str) -> list[str]:
        return list(
            self.session.scalars(
                select(StudentEnrolmentRecord.recurring_slot_id)
                .where(
                    StudentEnrolmentRecord.business_id == self.business_id,
                    StudentEnrolmentRecord.student_id == record_id,
                    StudentEnrolmentRecord.is_active.is_(True),
                )
                .order_by(StudentEnrolmentRecord.recurring_slot_id)
            )
        )

    def create_student(self, fields: StudentFields) -> StudentRecord:
        for slot_id in fields.recurring_slot_ids:
            self.reference(RecurringSlotRecord, slot_id)
        record = StudentRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_fields(record, fields)
        self.session.add(record)
        self.session.flush()
        self._update_memberships(record.id, fields.recurring_slot_ids, [])
        self.commit()
        return record

    def update_student(self, record_id: str, fields: StudentUpdate) -> StudentRecord:
        record = self.get_student(record_id)
        self.check_version(record, fields.version)
        memberships = list(
            self.session.scalars(
                select(StudentEnrolmentRecord).where(
                    StudentEnrolmentRecord.business_id == self.business_id,
                    StudentEnrolmentRecord.student_id == record.id,
                )
            )
        )
        current_ids = {
            membership.recurring_slot_id for membership in memberships if membership.is_active
        }
        restoring = fields.is_active and not record.is_active
        for slot_id in fields.recurring_slot_ids:
            self.reference(
                RecurringSlotRecord,
                slot_id,
                allow_inactive=slot_id in current_ids and not restoring,
            )
        self._set_fields(record, fields)
        self._update_memberships(record.id, fields.recurring_slot_ids, memberships)
        self.commit(record)
        return record

    def _update_memberships(
        self, student_id: str, slot_ids: list[str], memberships: list[StudentEnrolmentRecord]
    ) -> None:
        selected = set(slot_ids)
        existing = {membership.recurring_slot_id: membership for membership in memberships}
        for slot_id, membership in existing.items():
            active = slot_id in selected
            if membership.is_active != active:
                membership.is_active = active
                membership.updated_at = datetime.now(UTC)
        for slot_id in selected - existing.keys():
            self.session.add(
                StudentEnrolmentRecord(
                    business_id=self.business_id,
                    student_id=student_id,
                    recurring_slot_id=slot_id,
                    is_active=True,
                )
            )

    @staticmethod
    def _set_fields(record: StudentRecord, fields: StudentFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.phone = fields.phone
        record.email = fields.email
        record.guardian_name = fields.guardian_name
        record.guardian_phone = fields.guardian_phone
        record.guardian_email = fields.guardian_email
        record.age_group = fields.age_group
        record.level = fields.level
        record.notes = fields.notes
        record.billing_frequency = fields.billing_frequency.value
