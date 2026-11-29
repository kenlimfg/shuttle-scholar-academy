from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from shuttle_scholar.management.schemas import Name, PositiveNumber


class ExpenseFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Name
    amount_minor: PositiveNumber


class ExpenseCreate(ExpenseFields):
    request_key: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    month: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
    lesson_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None


class ExpenseUpdate(ExpenseFields):
    version: PositiveNumber


class ExpenseReverse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: PositiveNumber


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    version: int
    month: str
    lesson_id: str | None
    description: str
    amount_minor: int
    currency: str
    is_reversed: bool
    created_at: datetime
    updated_at: datetime


class CurrencyFigures(BaseModel):
    currency: str
    attributable_income_minor: int = 0
    cash_received_minor: int = 0
    outstanding_fees_minor: int = 0
    unused_credits_minor: int = 0
    confirmed_resource_cost_minor: int = 0
    manual_lesson_cost_minor: int = 0
    general_expense_minor: int = 0
    estimated_profit_minor: int | None = 0
    proposed_resource_cost_minor: int = 0
    unknown_confirmed_cost_count: int = 0
    unknown_proposed_cost_count: int = 0
    unpriced_booking_count: int = 0


class LessonFigures(CurrencyFigures):
    lesson_id: str
    title: str
    starts_at: datetime
    local_date: date
    participant_count: int


class DayFigures(BaseModel):
    date: date
    figures: list[CurrencyFigures]


class ReportResponse(BaseModel):
    month: str
    currency: str
    business_timezone: str
    totals: list[CurrencyFigures]
    days: list[DayFigures]
    lessons: list[LessonFigures]
    expenses: list[ExpenseResponse]
