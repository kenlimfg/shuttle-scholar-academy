from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus, ParticipationKind
from shuttle_scholar.lesson_resources.schemas import LessonSummary
from shuttle_scholar.management.domain import BillingFrequency, FeeScope, RateUnit
from shuttle_scholar.management.schemas import Amount, Notes, PositiveNumber, ReferenceId


class RosterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: PositiveNumber


class AddParticipantRequest(RosterRequest):
    student_id: ReferenceId
    kind: ParticipationKind
    participation_type_id: ReferenceId | None = None
    fee_amount_minor: Amount | None = None
    billing_frequency: BillingFrequency | None = None

    @model_validator(mode="after")
    def validate_addition(self) -> Self:
        if self.kind == ParticipationKind.REGULAR:
            raise ValueError("Choose a trial or ad hoc addition.")
        if self.kind == ParticipationKind.TRIAL and self.fee_amount_minor is None:
            raise ValueError("Enter the trial price explicitly; zero is allowed.")
        return self


class AttendanceRequest(RosterRequest):
    attendance_status: AttendanceStatus
    attendance_note: Notes


class AttendanceMark(BaseModel):
    participant_id: ReferenceId
    status: AttendanceStatus


class CalendarMarksRequest(RosterRequest):
    marks: list[AttendanceMark] = Field(min_length=1)


class MoveRequest(RosterRequest):
    target_lesson_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    target_version: PositiveNumber
    same_week: bool = False
    target_month: (
        Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")] | None
    ) = None


class MoveOption(BaseModel):
    lesson: LessonSummary
    version: int


class AttendanceParticipant(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    student_id: str
    student_name: str
    billing_frequency: BillingFrequency
    kind: ParticipationKind
    participation_type_id: str
    participation_type_name: str
    attendance_status: AttendanceStatus
    attendance_note: str
    booking_status: BookingStatus
    included: bool
    source_active: bool
    operational_added: bool
    advance_notice: bool
    paid_rollover: bool
    effective_included: bool
    fee_amount_minor: int | None
    fee_unit: RateUnit
    fee_scope: FeeScope
    fee_currency: str
    fee_duration_minutes: int
    root_participant_id: str
    previous_participant_id: str | None
    moved_to_participant_id: str | None
    moved_to_lesson_id: str | None


class AttendanceHistory(BaseModel):
    participant_id: str
    lesson_id: str
    lesson_title: str
    starts_at: datetime
    student_name: str
    kind: ParticipationKind
    participation_type_id: str
    participation_type_name: str
    booking_status: BookingStatus
    attendance_status: AttendanceStatus
    root_participant_id: str
    previous_participant_id: str | None


class AttendanceResponse(BaseModel):
    lesson: LessonSummary
    version: int
    participants: list[AttendanceParticipant]
    history: list[AttendanceHistory]


class MoveResponse(BaseModel):
    source: AttendanceResponse
    target: AttendanceResponse
