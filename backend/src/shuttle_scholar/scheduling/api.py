from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from shuttle_scholar.scheduling.application import list_lessons

router = APIRouter(tags=["scheduling"])


class LessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str
    participant_count: int


class LessonListingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    data_mode: Literal["sample"]
    business_timezone: str
    lessons: list[LessonResponse]


@router.get("/lessons", response_model=LessonListingResponse)
def get_lessons() -> LessonListingResponse:
    return LessonListingResponse.model_validate(list_lessons())
