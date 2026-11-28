from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from shuttle_scholar.auth.dependencies import AppSettings, CurrentIdentity, DatabaseSession
from shuttle_scholar.config import DataMode
from shuttle_scholar.scheduling.application import list_lessons

router = APIRouter(tags=["scheduling"])


class LessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    participant_count: int


class LessonListingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    data_mode: DataMode
    business_timezone: str
    lessons: list[LessonResponse]


@router.get("/lessons", response_model=LessonListingResponse)
def get_lessons(
    identity: CurrentIdentity, session: DatabaseSession, settings: AppSettings
) -> LessonListingResponse:
    return LessonListingResponse.model_validate(
        list_lessons(session, identity.user.business_id, settings.data_mode)
    )
