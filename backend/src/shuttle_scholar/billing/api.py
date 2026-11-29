from typing import Annotated

from fastapi import APIRouter, Depends, Query

from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.billing.schemas import (
    BillingResponse,
    BillResponse,
    BookingBillingRequest,
    GenerateChargesRequest,
    ReceiptRequest,
    SettlementRequest,
)
from shuttle_scholar.billing.service import BillingService

router = APIRouter(tags=["billing"])


def get_billing_service(session: DatabaseSession, identity: CurrentIdentity) -> BillingService:
    return BillingService(session, identity)


Billing = Annotated[BillingService, Depends(get_billing_service)]


@router.get("/billing")
def read_billing(
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")], service: Billing
) -> BillingResponse:
    return service.read(month)


@router.post("/billing/{month}/generate")
def generate_charges(month: str, body: GenerateChargesRequest, service: Billing) -> BillingResponse:
    return service.generate(month, body)


@router.put("/participants/{participant_id}/billing")
def override_booking(
    participant_id: str, body: BookingBillingRequest, service: Billing
) -> BillingResponse:
    return service.override(participant_id, body)


@router.post("/bills/{bill_id}/settle")
def settle_bill(bill_id: str, body: SettlementRequest, service: Billing) -> BillResponse:
    return service.settle(bill_id, body)


@router.post("/bills/{bill_id}/receipts")
def record_receipt(bill_id: str, body: ReceiptRequest, service: Billing) -> BillResponse:
    return service.receipt(bill_id, body)
