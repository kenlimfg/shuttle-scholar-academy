from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from shuttle_scholar.management.domain import BillingFrequency, FeeScope, RateUnit
from shuttle_scholar.management.schemas import PositiveNumber
from shuttle_scholar.planning.domain import PlanStatus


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


class ParticipantResponse(BaseModel):
    id: str
    student_id: str
    student_name: str
    billing_frequency: BillingFrequency
    source_active: bool
    included: bool
    effective_included: bool


class MonthlyLessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    recurring_slot_id: str
    local_date: date
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    class_type_name: str
    fee_amount_minor: int | None
    fee_unit: RateUnit
    fee_scope: FeeScope
    players_per_court: int | None
    players_per_coach: int | None
    source_active: bool
    is_closed: bool
    participant_count: int
    participants: list[ParticipantResponse] = Field(default_factory=list)


class MonthlyPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    month: str
    version: int
    status: PlanStatus
    business_timezone: str
    currency: str
    created_at: datetime
    updated_at: datetime
    lessons: list[MonthlyLessonResponse] = Field(default_factory=list)
