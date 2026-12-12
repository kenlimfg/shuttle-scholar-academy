import calendar
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class PlanStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"


class PlanningValidationError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class PlanningMonth:
    year: int
    month: int

    @classmethod
    def parse(cls, value: str) -> "PlanningMonth":
        if re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value) is None:
            raise PlanningValidationError("Choose a month in YYYY-MM format.")
        year, month = (int(part) for part in value.split("-"))
        if year < 1:
            raise PlanningValidationError("The planning year must be between 0001 and 9999.")
        return cls(year, month)

    def dates_for_weekday(self, weekday: int) -> tuple[date, ...]:
        first = date(self.year, self.month, 1)
        first_day = 1 + (weekday - first.isoweekday()) % 7
        last_day = calendar.monthrange(self.year, self.month)[1]
        return tuple(date(self.year, self.month, day) for day in range(first_day, last_day + 1, 7))

    def contains(self, value: date) -> bool:
        return value.year == self.year and value.month == self.month

    def last_date(self) -> date:
        return date(self.year, self.month, calendar.monthrange(self.year, self.month)[1])


@dataclass(frozen=True, slots=True)
class LessonTimes:
    starts_at: datetime
    ends_at: datetime


class LessonClock:
    def __init__(self, timezone_name: str) -> None:
        try:
            self.timezone = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise PlanningValidationError(
                f"Unsupported business timezone: {timezone_name}."
            ) from error

    def lesson_times(self, local_date: date, start_time: str, duration_minutes: int) -> LessonTimes:
        if re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start_time) is None:
            raise PlanningValidationError("A regular class has an invalid local start time.")
        if not 1 <= duration_minutes <= 1440:
            raise PlanningValidationError("A regular class duration must be 1 to 1440 minutes.")
        try:
            local_start = datetime.combine(local_date, time.fromisoformat(start_time))
            local_end = local_start + timedelta(minutes=duration_minutes)
            starts_at = self._to_utc(local_start)
            ends_at = self._to_utc(local_end)
        except (OverflowError, ValueError) as error:
            raise PlanningValidationError(
                "This lesson falls outside the supported date range."
            ) from error
        if ends_at - starts_at != timedelta(minutes=duration_minutes):
            raise PlanningValidationError(
                "A regular class crosses a timezone clock change. "
                "Adjust its time before generating."
            )
        return LessonTimes(starts_at, ends_at)

    def _to_utc(self, local: datetime) -> datetime:
        candidates: set[datetime] = set()
        for fold in (0, 1):
            utc = local.replace(tzinfo=self.timezone, fold=fold).astimezone(UTC)
            if utc.astimezone(self.timezone).replace(tzinfo=None) == local:
                candidates.add(utc)
        label = local.strftime("%Y-%m-%d %H:%M")
        if not candidates:
            raise PlanningValidationError(
                f"Local time {label} does not exist in {self.timezone.key}. "
                "Adjust the regular class."
            )
        if len(candidates) != 1:
            raise PlanningValidationError(
                f"Local time {label} is ambiguous in {self.timezone.key}. Adjust the regular class."
            )
        return candidates.pop()
