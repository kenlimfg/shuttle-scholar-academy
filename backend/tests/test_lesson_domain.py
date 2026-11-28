from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from shuttle_scholar.scheduling.domain import Lesson


@pytest.fixture
def lesson() -> Lesson:
    return Lesson(
        id="lesson-under-test",
        title="Group lesson",
        starts_at=datetime(2026, 12, 5, 1, tzinfo=UTC),
        ends_at=datetime(2026, 12, 5, 2, tzinfo=UTC),
        venue_name="Example venue",
        participant_count=6,
    )


@pytest.mark.parametrize("field", ["starts_at", "ends_at"])
def test_rejects_timestamps_without_a_timezone(lesson: Lesson, field: str) -> None:
    with pytest.raises(ValueError, match="must include a timezone"):
        if field == "starts_at":
            replace(lesson, starts_at=datetime(2026, 12, 5, 1))
        else:
            replace(lesson, ends_at=datetime(2026, 12, 5, 1))


@pytest.mark.parametrize("field", ["starts_at", "ends_at"])
def test_rejects_timestamps_not_converted_to_utc(lesson: Lesson, field: str) -> None:
    local_time = datetime(2026, 12, 5, 9, tzinfo=timezone(timedelta(hours=8)))
    with pytest.raises(ValueError, match="must use UTC"):
        if field == "starts_at":
            replace(lesson, starts_at=local_time)
        else:
            replace(lesson, ends_at=local_time)


@pytest.mark.parametrize("duration", [timedelta(0), timedelta(minutes=-1)])
def test_rejects_zero_or_negative_duration(lesson: Lesson, duration: timedelta) -> None:
    with pytest.raises(ValueError, match="must end after"):
        replace(lesson, ends_at=lesson.starts_at + duration)


def test_rejects_negative_participant_count(lesson: Lesson) -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        replace(lesson, participant_count=-1)


def test_allows_a_lesson_without_participants(lesson: Lesson) -> None:
    assert replace(lesson, participant_count=0).participant_count == 0
