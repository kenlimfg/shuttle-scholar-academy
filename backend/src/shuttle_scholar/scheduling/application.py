from dataclasses import dataclass
from typing import Literal

from shuttle_scholar.scheduling.domain import Lesson
from shuttle_scholar.scheduling.sample_data import BUSINESS_TIMEZONE, load_sample_lessons


@dataclass(frozen=True, slots=True)
class LessonListing:
    business_timezone: str
    lessons: tuple[Lesson, ...]
    data_mode: Literal["sample"] = "sample"


def list_lessons() -> LessonListing:
    return LessonListing(
        business_timezone=BUSINESS_TIMEZONE,
        lessons=load_sample_lessons(),
    )
