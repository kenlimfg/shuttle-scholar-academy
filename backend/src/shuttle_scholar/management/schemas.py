from datetime import datetime
from typing import Annotated, ClassVar, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from shuttle_scholar.attendance.domain import ParticipationKind
from shuttle_scholar.management.domain import BillingFrequency, FeeScope, RateUnit
from shuttle_scholar.persistence.models import (
    ClassTypeRecord,
    CoachRecord,
    CourtRecord,
    StudentRecord,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ReferenceId = Annotated[str, StringConstraints(min_length=1, max_length=36)]
Notes = Annotated[str, StringConstraints(max_length=2000)]
Phone = Annotated[str, StringConstraints(max_length=50)]
Amount = Annotated[int, Field(strict=True, ge=0, le=9007199254740991)]
PositiveNumber = Annotated[int, Field(strict=True, gt=0, le=9007199254740991)]


class ManagedFields(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    name: Name
    is_active: Annotated[bool, Field(strict=True)] = True


class RecordMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    version: int
    created_at: datetime
    updated_at: datetime


class UpdateVersion(BaseModel):
    version: PositiveNumber
    optional_update_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def require_all_fields(cls, value: object) -> object:
        if isinstance(value, dict):
            missing = set(cls.model_fields) - value.keys() - cls.optional_update_fields
            if missing:
                fields = ", ".join(sorted(missing))
                raise ValueError(f"Include every editable field when updating: {fields}.")
        return value


class ParticipationTypeFields(ManagedFields):
    kind: ParticipationKind


class ParticipationTypeUpdate(ParticipationTypeFields, UpdateVersion):
    pass


class ParticipationTypeResponse(ParticipationTypeFields, RecordMetadata):
    pass


class StudentFields(ManagedFields):
    phone: Phone | None = None
    email: EmailStr | None = None
    guardian_name: Annotated[str, StringConstraints(max_length=120)] | None = None
    guardian_phone: Phone | None = None
    guardian_email: EmailStr | None = None
    age_group: Annotated[str, StringConstraints(max_length=50)] | None = None
    level: Annotated[str, StringConstraints(max_length=80)] | None = None
    notes: Notes = ""
    billing_frequency: BillingFrequency = BillingFrequency.MONTHLY
    recurring_slot_ids: list[ReferenceId] = Field(default_factory=list)

    @field_validator(
        "phone",
        "email",
        "guardian_name",
        "guardian_phone",
        "guardian_email",
        "age_group",
        "level",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("recurring_slot_ids")
    @classmethod
    def reject_duplicate_slots(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Each recurring slot may be selected only once.")
        return value


class StudentUpdate(StudentFields, UpdateVersion):
    pass


class StudentResponse(StudentFields, RecordMetadata):
    @classmethod
    def from_record(cls, record: StudentRecord, slot_ids: list[str]) -> Self:
        fields = StudentFields.model_validate(record).model_dump()
        fields.update(RecordMetadata.model_validate(record).model_dump())
        fields["recurring_slot_ids"] = slot_ids
        return cls.model_validate(fields)


class ClassTypeFields(ManagedFields):
    description: Notes = ""
    fee_amount_minor: Amount | None = None
    fee_unit: RateUnit
    fee_scope: FeeScope
    players_per_court: PositiveNumber | None = None
    players_per_coach: PositiveNumber | None = None


class ClassTypeUpdate(ClassTypeFields, UpdateVersion):
    pass


class ClassTypeResponse(ClassTypeFields, RecordMetadata):
    currency: str

    @classmethod
    def from_record(cls, record: ClassTypeRecord, currency: str) -> Self:
        fields = ClassTypeFields.model_validate(record).model_dump()
        fields.update(RecordMetadata.model_validate(record).model_dump())
        return cls.model_validate({**fields, "currency": currency})


class VenueFields(ManagedFields):
    address: Annotated[str, StringConstraints(max_length=300)] = ""
    notes: Notes = ""


class VenueUpdate(VenueFields, UpdateVersion):
    pass


class VenueResponse(VenueFields, RecordMetadata):
    pass


class CourtFields(ManagedFields):
    venue_id: ReferenceId
    court_type: Name
    hourly_rate_minor: Amount | None = None
    notes: Notes = ""


class CourtUpdate(CourtFields, UpdateVersion):
    pass


class CourtResponse(CourtFields, RecordMetadata):
    currency: str

    @classmethod
    def from_record(cls, record: CourtRecord, currency: str) -> Self:
        fields = CourtFields.model_validate(record).model_dump()
        fields.update(RecordMetadata.model_validate(record).model_dump())
        return cls.model_validate({**fields, "currency": currency})


class CoachFields(ManagedFields):
    phone: Phone | None = None
    email: EmailStr | None = None
    rate_amount_minor: Amount | None = None
    rate_unit: RateUnit
    notes: Notes = ""

    @field_validator("phone", "email", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class CoachUpdate(CoachFields, UpdateVersion):
    pass


class CoachResponse(CoachFields, RecordMetadata):
    currency: str

    @classmethod
    def from_record(cls, record: CoachRecord, currency: str) -> Self:
        fields = CoachFields.model_validate(record).model_dump()
        fields.update(RecordMetadata.model_validate(record).model_dump())
        return cls.model_validate({**fields, "currency": currency})


class RecurringSlotFields(ManagedFields):
    usual_coach_ids: list[ReferenceId] = Field(default_factory=list)
    class_type_id: ReferenceId
    venue_id: ReferenceId | None = None
    weekday: Annotated[int, Field(strict=True, ge=1, le=7)]
    start_time: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
    duration_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)]
    notes: Notes = ""

    @field_validator("usual_coach_ids")
    @classmethod
    def distinct_coaches(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("Choose each teaching coach only once.")
        return ids


class RecurringSlotUpdate(RecurringSlotFields, UpdateVersion):
    # Older clients update class details without sending teaching-coach defaults.
    optional_update_fields = frozenset({"usual_coach_ids"})


class RecurringSlotResponse(RecurringSlotFields, RecordMetadata):
    pass


class CollectionResponse[Item: BaseModel](BaseModel):
    items: list[Item]
