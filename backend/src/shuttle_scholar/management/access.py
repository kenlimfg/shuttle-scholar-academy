from datetime import UTC, datetime
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from shuttle_scholar.auth.domain import PermissionDenied, SessionIdentity, UserRole
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, StaleCatalogVersion
from shuttle_scholar.persistence.models import BusinessRecord, ManagedRecord

Record = TypeVar("Record", bound=ManagedRecord)
STALE_RECORD = "This record changed. Reload the latest version and try again."


class OwnerCatalogAccess:
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        if identity.user.role != UserRole.OWNER:
            raise PermissionDenied("Only owners can manage students and resources.")
        self.session = session
        self.business_id = identity.user.business_id

    @property
    def currency(self) -> str:
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Record not found.")
        return business.currency

    def record(self, model: type[Record], record_id: str) -> Record:
        record = self.session.get(model, (record_id, self.business_id))
        if record is None:
            raise CatalogNotFound("Record not found.")
        return record

    def records(self, model: type[Record], include_inactive: bool) -> list[Record]:
        query = select(model).where(model.business_id == self.business_id)
        if not include_inactive:
            query = query.where(model.is_active.is_(True))
        return list(self.session.scalars(query.order_by(model.name, model.id)))

    def reference(
        self, model: type[Record], record_id: str, *, allow_inactive: bool = False
    ) -> Record:
        record = self.record(model, record_id)
        if not record.is_active and not allow_inactive:
            raise CatalogConflict("This reference is inactive. Choose an active record.")
        return record

    @staticmethod
    def check_version(record: ManagedRecord, version: int) -> None:
        if record.version != version:
            raise StaleCatalogVersion(STALE_RECORD)

    def commit(self, updated_record: ManagedRecord | None = None) -> None:
        if updated_record is not None:
            updated_record.version += 1
            updated_record.updated_at = datetime.now(UTC)
        try:
            self.session.commit()
        except StaleDataError as error:
            self.session.rollback()
            raise StaleCatalogVersion(STALE_RECORD) from error
