from typing import Annotated

from fastapi import APIRouter, Depends, Query

from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.reporting.expenses import ExpenseService
from shuttle_scholar.reporting.schemas import (
    ExpenseCreate,
    ExpenseResponse,
    ExpenseReverse,
    ExpenseUpdate,
    ReportResponse,
)
from shuttle_scholar.reporting.service import ReportingService

router = APIRouter(tags=["financial reports"])


def get_reporting_service(session: DatabaseSession, identity: CurrentIdentity) -> ReportingService:
    return ReportingService(session, identity)


def get_expense_service(session: DatabaseSession, identity: CurrentIdentity) -> ExpenseService:
    return ExpenseService(session, identity)


Reporting = Annotated[ReportingService, Depends(get_reporting_service)]
Expenses = Annotated[ExpenseService, Depends(get_expense_service)]


@router.get("/reports")
def read_report(
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")], service: Reporting
) -> ReportResponse:
    return service.read(month)


@router.post("/expenses", status_code=201)
def create_expense(body: ExpenseCreate, service: Expenses) -> ExpenseResponse:
    return service.create(body)


@router.put("/expenses/{expense_id}")
def update_expense(expense_id: str, body: ExpenseUpdate, service: Expenses) -> ExpenseResponse:
    return service.update(expense_id, body)


@router.post("/expenses/{expense_id}/reverse")
def reverse_expense(expense_id: str, body: ExpenseReverse, service: Expenses) -> ExpenseResponse:
    return service.reverse(expense_id, body)
