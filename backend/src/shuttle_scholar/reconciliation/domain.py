from enum import StrEnum


class EntitlementStatus(StrEnum):
    AVAILABLE = "available"
    MAKEUP = "makeup"
    CREDIT_APPLIED = "credit_applied"
    CANCELLED_UNPAID = "cancelled_unpaid"
    REVERSED = "reversed"
