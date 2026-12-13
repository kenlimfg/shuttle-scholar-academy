from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from shuttle_scholar.management.domain import BillingFrequency, FeeScope, RateUnit
from shuttle_scholar.management.schemas import Amount, Notes, PositiveNumber, ReferenceId
from shuttle_scholar.reconciliation.schemas import AvailableCarryover


class GenerateChargesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_court_costs: Annotated[bool, Field(strict=True)] = False


class BookingBillingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: PositiveNumber
    billing_frequency: BillingFrequency
    fee_amount_minor: Amount | None = None


class SettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    version: PositiveNumber


class Allocation(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    charge_id: ReferenceId
    amount_minor: PositiveNumber


class ReceiptRequest(SettlementRequest):
    amount_minor: PositiveNumber
    note: Notes = ""
    allocations: list[Allocation] | None = None

    @model_validator(mode="after")
    def validate_allocations(self) -> Self:
        if self.allocations is not None:
            ids = [row.charge_id for row in self.allocations]
            if len(set(ids)) != len(ids):
                raise ValueError("Allocate to each charge only once.")
            if sum(row.amount_minor for row in self.allocations) != self.amount_minor:
                raise ValueError("Allocations must equal the amount received.")
        return self


class BookingBilling(BaseModel):
    participant_id: str
    lesson_id: str
    lesson_title: str
    starts_at: datetime
    student_id: str
    student_name: str
    billing_frequency: BillingFrequency
    version: int
    fee_amount_minor: int | None
    fee_unit: RateUnit
    fee_scope: FeeScope
    fee_duration_minutes: int
    currency: str
    amount_minor: int | None
    pricing_issue: str | None
    charge_id: str | None
    awaiting_reply: bool = False
    awaiting_student_reply: bool = False


class ChargeResponse(BaseModel):
    id: str
    participant_id: str
    lesson_id: str
    lesson_title: str
    starts_at: datetime
    amount_minor: int
    fee_amount_minor: int
    court_amount_minor: int
    received_minor: int
    waived_minor: int = 0
    credited_minor: int = 0
    balance_minor: int


class ReceiptResponse(BaseModel):
    id: str
    request_key: str
    amount_minor: int
    note: str
    created_at: datetime
    allocations: list[Allocation]


class BillResponse(BaseModel):
    id: str
    student_id: str
    student_name: str
    month: str
    billing_frequency: BillingFrequency
    currency: str
    version: int
    total_minor: int
    received_minor: int
    waived_minor: int = 0
    credited_minor: int = 0
    balance_minor: int
    charges: list[ChargeResponse]
    receipts: list[ReceiptResponse]
    applied_carryovers: list[AvailableCarryover] = Field(default_factory=list)


class BillingResponse(BaseModel):
    month: str
    currency: str
    business_timezone: str
    bookings: list[BookingBilling]
    bills: list[BillResponse]
    carryovers: list[AvailableCarryover] = Field(default_factory=list)
