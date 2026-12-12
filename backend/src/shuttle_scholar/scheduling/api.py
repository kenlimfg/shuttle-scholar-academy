from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from shuttle_scholar.auth.dependencies import AppSettings, CurrentIdentity, DatabaseSession
from shuttle_scholar.config import DataMode
from shuttle_scholar.scheduling.application import list_lessons
from shuttle_scholar.scheduling.calendar import CalendarResponse, CalendarService
from shuttle_scholar.scheduling.lesson_changes import (
    ApplyLessonChange,
    LessonChangePreview,
    LessonChangeRequest,
    LessonChangeResult,
    LessonChanges,
)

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


@router.get("/calendar")
def get_calendar(
    identity: CurrentIdentity,
    session: DatabaseSession,
    settings: AppSettings,
    month: str | None = None,
) -> CalendarResponse:
    return CalendarService(session, identity, settings.data_mode).read(month)


@router.post("/lessons/{lesson_id}/change-preview")
def preview_lesson_change(
    lesson_id: str, body: LessonChangeRequest, identity: CurrentIdentity, session: DatabaseSession
) -> LessonChangePreview:
    return LessonChanges(session, identity).preview(lesson_id, body)


@router.post("/lessons/{lesson_id}/change")
def change_lesson(
    lesson_id: str, body: ApplyLessonChange, identity: CurrentIdentity, session: DatabaseSession
) -> LessonChangeResult:
    return LessonChanges(session, identity).apply(lesson_id, body)
