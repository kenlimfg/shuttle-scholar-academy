from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class Lesson:
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    participant_count: int

    def __post_init__(self) -> None:
        for timestamp in (self.starts_at, self.ends_at):
            if timestamp.utcoffset() is None:
                raise ValueError("Lesson timestamps must include a timezone.")
            if timestamp.utcoffset() != timedelta(0):
                raise ValueError("Lesson timestamps must use UTC.")

        if self.ends_at <= self.starts_at:
            raise ValueError("A lesson must end after it starts.")
        if self.participant_count < 0:
            raise ValueError("Participant count cannot be negative.")
