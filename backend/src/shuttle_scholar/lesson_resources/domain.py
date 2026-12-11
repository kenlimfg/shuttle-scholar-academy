from datetime import timedelta
from enum import StrEnum

from shuttle_scholar.management.domain import RateUnit
from shuttle_scholar.planning.domain import PlanningValidationError

MAX_SAFE_INTEGER = 9007199254740991


class ResourceKind(StrEnum):
    COURT = "court"
    COACH = "coach"


class AssignmentStatus(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"


def required_resources(participants: int, per_resource: int | None) -> int | None:
    if per_resource is None:
        return None
    return (participants + per_resource - 1) // per_resource


class ResourceCost:
    @staticmethod
    def estimate(amount: int | None, unit: RateUnit, duration: timedelta) -> int | None:
        if amount is None:
            return None
        if unit == RateUnit.LESSON:
            return amount
        microseconds = duration // timedelta(microseconds=1)
        hour = 3_600_000_000
        # Round each assignment half up without binary floating-point conversion.
        return ResourceCost.checked((amount * microseconds * 2 + hour) // (hour * 2))

    @staticmethod
    def checked(amount: int) -> int:
        if amount > MAX_SAFE_INTEGER:
            raise PlanningValidationError(
                "The estimated resource cost exceeds the supported limit."
            )
        return amount
