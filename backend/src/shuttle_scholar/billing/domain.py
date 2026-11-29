from shuttle_scholar.management.domain import CatalogConflict, RateUnit

MAX_AMOUNT = 9007199254740991


class ChargePricing:
    @staticmethod
    def amount(rate: int, unit: str, duration_minutes: int) -> int:
        # Half-up integer rounding keeps half-cent hourly fees deterministic.
        result = (rate * duration_minutes + 30) // 60 if unit == RateUnit.HOUR.value else rate
        return ChargePricing.checked(result)

    @staticmethod
    def checked(amount: int) -> int:
        if not 0 <= amount <= MAX_AMOUNT:
            raise CatalogConflict("The calculated amount exceeds the supported money range.")
        return amount

    @staticmethod
    def share(total: int, count: int, index: int) -> int:
        quotient, remainder = divmod(total, count)
        return quotient + (1 if index < remainder else 0)
