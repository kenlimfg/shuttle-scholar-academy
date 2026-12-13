from datetime import datetime

from pydantic import BaseModel, ConfigDict

from shuttle_scholar.attendance.schemas import MoveOption, RosterRequest
from shuttle_scholar.management.schemas import Notes, PositiveNumber, ReferenceId
from shuttle_scholar.reconciliation.domain import EntitlementStatus


class ReconciliationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: PositiveNumber
    note: Notes = ""


class ApprovalRequest(ReconciliationRequest):
    bill_version: PositiveNumber


class AdvanceNoticeRequest(RosterRequest):
    bill_version: PositiveNumber | None
    carry_over: bool


class AdvanceNoticeOptions(BaseModel):
    version: int
    bill_version: int | None
    can_carry_over: bool
    payment_note: str
    reply_month: str | None = None
    lessons: list[MoveOption]


class MakeupRequest(ReconciliationRequest):
    target_lesson_id: str
    target_version: PositiveNumber


class CreditRequest(ReconciliationRequest):
    target_bill_id: ReferenceId
    bill_version: PositiveNumber


class ReconciliationCandidate(BaseModel):
    participant_id: str
    lesson_id: str
    lesson_title: str
    starts_at: datetime
    student_id: str
    student_name: str
    charge_id: str
    amount_minor: int
    received_minor: int
    currency: str
    version: int
    bill_version: int


class ReconciliationEvent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    action: str
    note: str
    actor_id: str
    replacement_participant_id: str | None
    target_bill_id: str | None
    created_at: datetime


class EntitlementResponse(BaseModel):
    id: str
    participant_id: str
    charge_id: str
    student_id: str
    student_name: str
    lesson_id: str
    lesson_title: str
    starts_at: datetime
    currency: str
    amount_minor: int
    waived_minor: int
    status: EntitlementStatus
    version: int
    replacement_participant_id: str | None
    target_bill_id: str | None
    events: list[ReconciliationEvent]


class ReconciliationResponse(BaseModel):
    month: str
    business_timezone: str
    candidates: list[ReconciliationCandidate]
    entitlements: list[EntitlementResponse]


class AvailableCarryover(BaseModel):
    id: str
    version: int
    student_id: str
    student_name: str
    lesson_title: str
    source_month: str
    original_bill_month: str
    starts_at: datetime
    amount_minor: int
    currency: str
    apply_on_prepare: bool = False
