from datetime import UTC, datetime

from shuttle_scholar.scheduling.domain import Lesson

BUSINESS_TIMEZONE = "Asia/Singapore"


def load_sample_lessons() -> tuple[Lesson, ...]:
    return (
        Lesson(
            id="sample-lesson-001",
            title="Adult group",
            starts_at=datetime(2026, 12, 5, 1, tzinfo=UTC),
            ends_at=datetime(2026, 12, 5, 2, tzinfo=UTC),
            venue_name="Sample Sports Hall",
            participant_count=6,
        ),
    )
