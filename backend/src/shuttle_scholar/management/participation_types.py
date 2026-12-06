from uuid import uuid4

from sqlalchemy import select

from shuttle_scholar.attendance.domain import ParticipationKind
from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.management.schemas import ParticipationTypeFields, ParticipationTypeUpdate
from shuttle_scholar.persistence.models import ParticipationTypeRecord


class ParticipationTypeService(OwnerCatalogAccess):
    def create(self, fields: ParticipationTypeFields) -> ParticipationTypeRecord:
        if fields.kind == ParticipationKind.REGULAR:
            raise CatalogConflict("Regular participation is managed by weekly enrolment.")
        self._check_name(fields.name)
        record = ParticipationTypeRecord(
            id=str(uuid4()),
            business_id=self.business_id,
            name=fields.name,
            kind=fields.kind.value,
            is_active=fields.is_active,
        )
        self.session.add(record)
        self.commit()
        return record

    def update(self, record_id: str, fields: ParticipationTypeUpdate) -> ParticipationTypeRecord:
        record = self.record(ParticipationTypeRecord, record_id)
        self.check_version(record, fields.version)
        if fields.kind.value != record.kind:
            raise CatalogConflict(
                "A participation type's fee rule cannot change. Create a new type instead."
            )
        if record.id in {kind.value for kind in ParticipationKind} and not fields.is_active:
            raise CatalogConflict("The three default participation types must remain active.")
        self._check_name(fields.name, record.id)
        record.name = fields.name
        record.is_active = fields.is_active
        self.commit(record)
        return record

    def _check_name(self, name: str, record_id: str | None = None) -> None:
        query = select(ParticipationTypeRecord.name).where(
            ParticipationTypeRecord.business_id == self.business_id,
        )
        if record_id is not None:
            query = query.where(ParticipationTypeRecord.id != record_id)
        folded_name = name.casefold()
        if any(existing.casefold() == folded_name for existing in self.session.scalars(query)):
            raise CatalogConflict("A participation type with this name already exists.")
