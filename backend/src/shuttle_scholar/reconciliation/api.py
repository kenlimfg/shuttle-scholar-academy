from typing import Annotated

from fastapi import APIRouter, Depends, Query

from shuttle_scholar.attendance.schemas import AttendanceResponse, RosterRequest
from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.reconciliation.schemas import (
    AdvanceNoticeOptions,
    AdvanceNoticeRequest,
    ApprovalRequest,
    CreditRequest,
    EntitlementResponse,
    MakeupRequest,
    ReconciliationRequest,
    ReconciliationResponse,
)
from shuttle_scholar.reconciliation.service import ReconciliationService

router = APIRouter(tags=["reconciliation"])


def get_reconciliation_service(
    session: DatabaseSession, identity: CurrentIdentity
) -> ReconciliationService:
    return ReconciliationService(session, identity)


Reconciliation = Annotated[ReconciliationService, Depends(get_reconciliation_service)]


@router.get("/participants/{participant_id}/advance-notice")
def advance_notice_options(participant_id: str, service: Reconciliation) -> AdvanceNoticeOptions:
    return service.notice_options(participant_id)


@router.post("/participants/{participant_id}/advance-notice")
def record_advance_notice(
    participant_id: str, body: AdvanceNoticeRequest, service: Reconciliation
) -> AttendanceResponse:
    return service.record_notice(participant_id, body)


@router.post("/participants/{participant_id}/restore-place")
def restore_place(
    participant_id: str, body: RosterRequest, service: Reconciliation
) -> AttendanceResponse:
    return service.restore_place(participant_id, body)


@router.get("/reconciliation")
def read_reconciliation(
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    service: Reconciliation,
) -> ReconciliationResponse:
    return service.read(month)


@router.post("/participants/{participant_id}/reconciliation")
def approve_absence(
    participant_id: str, body: ApprovalRequest, service: Reconciliation
) -> EntitlementResponse:
    return service.approve(participant_id, body)


@router.post("/reconciliation/{entitlement_id}/makeup")
def book_makeup(
    entitlement_id: str, body: MakeupRequest, service: Reconciliation
) -> EntitlementResponse:
    return service.makeup(entitlement_id, body)


@router.post("/reconciliation/{entitlement_id}/apply-credit")
def apply_credit(
    entitlement_id: str, body: CreditRequest, service: Reconciliation
) -> EntitlementResponse:
    return service.apply_credit(entitlement_id, body)


@router.post("/reconciliation/{entitlement_id}/reverse")
def reverse_reconciliation(
    entitlement_id: str, body: ReconciliationRequest, service: Reconciliation
) -> EntitlementResponse:
    return service.reverse(entitlement_id, body)
