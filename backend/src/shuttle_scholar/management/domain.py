from enum import StrEnum


class BillingFrequency(StrEnum):
    MONTHLY = "monthly"
    AFTER_LESSON = "after_lesson"


class RateUnit(StrEnum):
    LESSON = "lesson"
    HOUR = "hour"


class FeeScope(StrEnum):
    STUDENT = "student"
    LESSON = "lesson"


class CatalogNotFound(Exception):
    pass


class CatalogConflict(Exception):
    pass


class StaleCatalogVersion(CatalogConflict):
    pass
