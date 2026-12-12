from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.management.schemas import (
    ClassTypeFields,
    ClassTypeUpdate,
    CoachFields,
    CoachUpdate,
    CourtFields,
    CourtUpdate,
    VenueFields,
    VenueUpdate,
)
from shuttle_scholar.persistence.models import (
    ClassTypeRecord,
    CoachRecord,
    CourtRecord,
    RecurringSlotCoachRecord,
    RecurringSlotRecord,
    VenueRecord,
)


class ResourceService(OwnerCatalogAccess):
    def list_class_types(self, include_inactive: bool) -> list[ClassTypeRecord]:
        return self.records(ClassTypeRecord, include_inactive)

    def get_class_type(self, record_id: str) -> ClassTypeRecord:
        return self.record(ClassTypeRecord, record_id)

    def create_class_type(self, fields: ClassTypeFields) -> ClassTypeRecord:
        record = ClassTypeRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_class_type_fields(record, fields)
        self.session.add(record)
        self.commit()
        return record

    def update_class_type(self, record_id: str, fields: ClassTypeUpdate) -> ClassTypeRecord:
        record = self.get_class_type(record_id)
        self.check_version(record, fields.version)
        if record.is_active and not fields.is_active:
            dependant = self.session.scalar(
                select(RecurringSlotRecord.id)
                .where(
                    RecurringSlotRecord.business_id == self.business_id,
                    RecurringSlotRecord.class_type_id == record.id,
                    RecurringSlotRecord.is_active.is_(True),
                )
                .limit(1)
            )
            if dependant is not None:
                raise CatalogConflict("Active recurring slots still use this class type.")
        self._set_class_type_fields(record, fields)
        self.commit(record)
        return record

    @staticmethod
    def _set_class_type_fields(record: ClassTypeRecord, fields: ClassTypeFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.description = fields.description
        record.fee_amount_minor = fields.fee_amount_minor
        record.fee_unit = fields.fee_unit.value
        record.fee_scope = fields.fee_scope.value
        record.players_per_court = fields.players_per_court
        record.players_per_coach = fields.players_per_coach

    def list_venues(self, include_inactive: bool) -> list[VenueRecord]:
        return self.records(VenueRecord, include_inactive)

    def get_venue(self, record_id: str) -> VenueRecord:
        return self.record(VenueRecord, record_id)

    def create_venue(self, fields: VenueFields) -> VenueRecord:
        record = VenueRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_venue_fields(record, fields)
        self.session.add(record)
        self.commit()
        return record

    def update_venue(self, record_id: str, fields: VenueUpdate) -> VenueRecord:
        record = self.get_venue(record_id)
        self.check_version(record, fields.version)
        if record.is_active and not fields.is_active:
            court = self.session.scalar(
                select(CourtRecord.id)
                .where(
                    CourtRecord.business_id == self.business_id,
                    CourtRecord.venue_id == record.id,
                    CourtRecord.is_active.is_(True),
                )
                .limit(1)
            )
            slot = self.session.scalar(
                select(RecurringSlotRecord.id)
                .where(
                    RecurringSlotRecord.business_id == self.business_id,
                    RecurringSlotRecord.venue_id == record.id,
                    RecurringSlotRecord.is_active.is_(True),
                )
                .limit(1)
            )
            if court is not None or slot is not None:
                raise CatalogConflict("Active courts or recurring slots still use this venue.")
        self._set_venue_fields(record, fields)
        self.commit(record)
        return record

    @staticmethod
    def _set_venue_fields(record: VenueRecord, fields: VenueFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.address = fields.address
        record.notes = fields.notes

    def list_courts(self, include_inactive: bool) -> list[CourtRecord]:
        return self.records(CourtRecord, include_inactive)

    def get_court(self, record_id: str) -> CourtRecord:
        return self.record(CourtRecord, record_id)

    def create_court(self, fields: CourtFields) -> CourtRecord:
        self.reference(VenueRecord, fields.venue_id)
        record = CourtRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_court_fields(record, fields)
        self.session.add(record)
        self.commit()
        return record

    def update_court(self, record_id: str, fields: CourtUpdate) -> CourtRecord:
        record = self.get_court(record_id)
        self.check_version(record, fields.version)
        restoring = fields.is_active and not record.is_active
        self.reference(
            VenueRecord,
            fields.venue_id,
            allow_inactive=fields.venue_id == record.venue_id and not restoring,
        )
        self._set_court_fields(record, fields)
        self.commit(record)
        return record

    @staticmethod
    def _set_court_fields(record: CourtRecord, fields: CourtFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.venue_id = fields.venue_id
        record.court_type = fields.court_type
        record.hourly_rate_minor = fields.hourly_rate_minor
        record.notes = fields.notes

    def list_coaches(self, include_inactive: bool) -> list[CoachRecord]:
        return self.records(CoachRecord, include_inactive)

    def get_coach(self, record_id: str) -> CoachRecord:
        return self.record(CoachRecord, record_id)

    def create_coach(self, fields: CoachFields) -> CoachRecord:
        record = CoachRecord(id=str(uuid4()), business_id=self.business_id)
        self._set_coach_fields(record, fields)
        self.session.add(record)
        self.commit()
        return record

    def update_coach(self, record_id: str, fields: CoachUpdate) -> CoachRecord:
        record = self.get_coach(record_id)
        self.check_version(record, fields.version)
        if record.is_active and not fields.is_active:
            slot_name = self.session.scalar(
                select(RecurringSlotRecord.name)
                .join(RecurringSlotCoachRecord)
                .where(
                    RecurringSlotRecord.business_id == self.business_id,
                    RecurringSlotRecord.is_active.is_(True),
                    RecurringSlotCoachRecord.coach_id == record.id,
                )
                .limit(1)
            )
            if slot_name is not None:
                raise CatalogConflict(
                    f"Remove this coach from the usual coaches for {slot_name} first."
                )
        self._set_coach_fields(record, fields)
        self.commit(record)
        return record

    @staticmethod
    def _set_coach_fields(record: CoachRecord, fields: CoachFields) -> None:
        record.name = fields.name
        record.is_active = fields.is_active
        record.phone = fields.phone
        record.email = fields.email
        record.rate_amount_minor = fields.rate_amount_minor
        record.rate_unit = fields.rate_unit.value
        record.notes = fields.notes
