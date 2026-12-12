from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shuttle_scholar.lesson_resources.domain import AssignmentStatus, ResourceKind
from shuttle_scholar.management.domain import RateUnit
from shuttle_scholar.management.schemas import Amount, PositiveNumber, ReferenceId
from shuttle_scholar.planning.domain import PlanStatus


class ResourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RateOverride(ResourceRequest):
    amount_minor: Amount | None
    unit: RateUnit


class AssignmentRequest(ResourceRequest):
    kind: ResourceKind
    resource_id: ReferenceId
    status: AssignmentStatus
    rate_override: RateOverride | None


class ResourcesRequest(ResourceRequest):
    version: PositiveNumber
    players_per_court_override: PositiveNumber | None
    players_per_coach_override: PositiveNumber | None
    assignments: list[AssignmentRequest]

    @model_validator(mode="after")
    def unique_resources(self) -> Self:
        keys = {(item.kind, item.resource_id) for item in self.assignments}
        if len(keys) != len(self.assignments):
            raise ValueError("Each resource may be assigned only once per lesson.")
        return self


class LessonSummary(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_id: str | None
    venue_name: str | None
    participant_count: int
    plan_status: PlanStatus
    currency: str
    business_timezone: str


class ResourceConflict(BaseModel):
    lesson_id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    status: AssignmentStatus


class AssignmentResponse(AssignmentRequest):
    name: str
    venue_name: str | None
    rate_amount_minor: int | None
    rate_unit: RateUnit
    estimated_cost_minor: int | None
    conflicts: list[ResourceConflict]
    is_active: bool
    venue_matches: bool


class ResourceCandidate(BaseModel):
    kind: ResourceKind
    resource_id: str
    name: str
    venue_id: str | None
    venue_name: str | None
    rate_amount_minor: int | None
    rate_unit: RateUnit
    conflicts: list[ResourceConflict]
    suggested: bool


class CapacityResponse(BaseModel):
    kind: ResourceKind
    players_per_resource: int | None
    required: int | None
    confirmed: int
    proposed: int
    shortfall: int | None
    planned_shortfall: int | None


class CostResponse(BaseModel):
    known_amount_minor: int
    unknown_count: int
    total_amount_minor: int | None


class ResourceCosts(BaseModel):
    confirmed: CostResponse
    proposed: CostResponse
    total: CostResponse


class ResourcesResponse(BaseModel):
    lesson: LessonSummary
    version: int
    players_per_court: int | None
    players_per_coach: int | None
    players_per_court_override: int | None
    players_per_coach_override: int | None
    capacity: list[CapacityResponse]
    assignments: list[AssignmentResponse]
    candidates: list[ResourceCandidate]
    costs: ResourceCosts
    availability_note: str


class LessonVersion(ResourceRequest):
    lesson_id: ReferenceId
    version: PositiveNumber


class CourtCopyDate(LessonVersion):
    local_date: date
    court_names: list[str]


class ConfirmedResourcesEditor(BaseModel):
    resources: ResourcesResponse
    other_dates: list[CourtCopyDate]
    preferred_coach_ids: list[str]


class ConfirmedResourcesRequest(ResourceRequest):
    version: PositiveNumber
    kind: ResourceKind
    resource_ids: list[ReferenceId]
    new_court_numbers: list[PositiveNumber] = Field(default_factory=list)
    other_dates: list[LessonVersion]

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if len(set(self.resource_ids)) != len(self.resource_ids):
            raise ValueError("Select each resource only once.")
        if len({item.lesson_id for item in self.other_dates}) != len(self.other_dates):
            raise ValueError("Select each lesson only once.")
        if self.new_court_numbers and self.kind != ResourceKind.COURT:
            raise ValueError("Court numbers are only used for court bookings.")
        if self.other_dates and (
            self.kind != ResourceKind.COURT or not (self.resource_ids or self.new_court_numbers)
        ):
            raise ValueError("Select at least one booked court to copy to other dates.")
        return self
