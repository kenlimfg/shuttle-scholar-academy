from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from shuttle_scholar.management.domain import BillingFrequency, FeeScope, RateUnit
from shuttle_scholar.management.schemas import Name, PositiveNumber, ReferenceId
from shuttle_scholar.planning.domain import PlanStatus
from shuttle_scholar.reconciliation.schemas import AvailableCarryover


class PlanningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GenerateRequest(PlanningRequest):
    version: PositiveNumber | None


class VersionRequest(PlanningRequest):
    version: PositiveNumber


class Selection(PlanningRequest):
    lesson_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    student_id: Annotated[str, StringConstraints(min_length=1, max_length=36)]
    included: Annotated[bool, Field(strict=True)]


class SelectionsRequest(VersionRequest):
    selections: list[Selection]

    @field_validator("selections")
    @classmethod
    def reject_duplicates(cls, selections: list[Selection]) -> list[Selection]:
        keys = {(selection.lesson_id, selection.student_id) for selection in selections}
        if len(keys) != len(selections):
            raise ValueError("Each lesson/student selection may appear only once.")
        return selections


class ClosuresRequest(VersionRequest):
    start_date: date
    end_date: date
    recurring_slot_id: Annotated[str, StringConstraints(min_length=1, max_length=36)] | None
    closed: Annotated[bool, Field(strict=True)]
    keep_assignments: Annotated[bool, Field(strict=True)] = False


class PlannedCourtsRequest(VersionRequest):
    court_ids: list[ReferenceId]
    new_court_numbers: list[PositiveNumber] = Field(default_factory=list)

    @field_validator("court_ids")
    @classmethod
    def distinct_courts(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("Choose each court only once.")
        return ids


class MonthlyCourtChoice(BaseModel):
    id: str
    name: str
    is_active: bool


class ReplyRequest(VersionRequest):
    recurring_slot_id: ReferenceId
    student_id: ReferenceId
    confirmed: Annotated[bool, Field(strict=True)]
    include_all: Annotated[bool, Field(strict=True)] | None = None
    expected_lesson_ids: (
        list[Annotated[str, StringConstraints(min_length=1, max_length=64)]] | None
    ) = None


class OneDateRequest(PlanningRequest):
    request_id: UUID
    local_date: date
    title: Name
    start_time: Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    duration_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)]
    venue_id: ReferenceId | None
    class_type_id: ReferenceId
    student_ids: list[ReferenceId]
    coach_ids: list[ReferenceId] = Field(default_factory=list)

    @field_validator("coach_ids")
    @classmethod
    def distinct_coaches(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("Choose each teaching coach only once.")
        return ids

    @field_validator("student_ids")
    @classmethod
    def distinct_students(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("Choose each student only once.")
        return ids


class OneDateResponse(BaseModel):
    id: str
    local_date: date


class ParticipantResponse(BaseModel):
    id: str
    student_id: str
    student_name: str
    billing_frequency: BillingFrequency
    source_active: bool
    included: bool
    effective_included: bool
    reply_confirmed: bool
    is_regular_enrolment: bool
    late_selection_editable: bool
    selection_editable: bool = False


class MonthlyLessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    recurring_slot_id: str
    local_date: date
    starts_at: datetime
    ends_at: datetime
    venue_id: str | None = None
    venue_name: str | None
    class_type_name: str
    fee_amount_minor: int | None
    fee_unit: RateUnit
    fee_scope: FeeScope
    players_per_court: int | None
    players_per_coach: int | None
    source_active: bool
    is_closed: bool
    closure_editable: bool = False
    court_ids: list[str] = Field(default_factory=list)
    court_choices: list[MonthlyCourtChoice] = Field(default_factory=list)
    participant_count: int
    participants: list[ParticipantResponse] = Field(default_factory=list)


class MonthlyPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    month: str
    version: int
    status: PlanStatus
    is_revision: bool = False
    business_timezone: str
    currency: str
    created_at: datetime
    updated_at: datetime
    lessons: list[MonthlyLessonResponse] = Field(default_factory=list)
    carried_lessons: list[AvailableCarryover] = Field(default_factory=list)
