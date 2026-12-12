from typing import Annotated

from fastapi import APIRouter, Depends, Query

from shuttle_scholar.attendance.schemas import (
    AddParticipantRequest,
    AttendanceRequest,
    AttendanceResponse,
    CalendarMarksRequest,
    MoveOption,
    MoveRequest,
    MoveResponse,
)
from shuttle_scholar.attendance.service import AttendanceService
from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.lesson_resources.schemas import LessonSummary
from shuttle_scholar.management.schemas import CollectionResponse

router = APIRouter(tags=["attendance"])


def get_attendance_service(
    session: DatabaseSession, identity: CurrentIdentity
) -> AttendanceService:
    return AttendanceService(session, identity)


Attendance = Annotated[AttendanceService, Depends(get_attendance_service)]


@router.get("/attendance-lessons")
def list_lessons(
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")], service: Attendance
) -> CollectionResponse[LessonSummary]:
    return CollectionResponse(items=service.list_lessons(month))


@router.get("/lessons/{lesson_id}/attendance")
def read_attendance(lesson_id: str, service: Attendance) -> AttendanceResponse:
    return service.read(lesson_id)


@router.put("/lessons/{lesson_id}/attendance-marks")
def save_calendar_marks(
    lesson_id: str, body: CalendarMarksRequest, service: Attendance
) -> AttendanceResponse:
    return service.calendar_marks(lesson_id, body)


@router.post("/lessons/{lesson_id}/participants", status_code=201)
def add_participant(
    lesson_id: str, body: AddParticipantRequest, service: Attendance
) -> AttendanceResponse:
    return service.add(lesson_id, body)


@router.put("/participants/{participant_id}/attendance")
def mark_attendance(
    participant_id: str, body: AttendanceRequest, service: Attendance
) -> AttendanceResponse:
    return service.mark(participant_id, body)


@router.post("/participants/{participant_id}/move")
def move_participant(participant_id: str, body: MoveRequest, service: Attendance) -> MoveResponse:
    return service.move(participant_id, body)


@router.get("/participants/{participant_id}/move-options")
def move_options(
    participant_id: str,
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    service: Attendance,
) -> list[MoveOption]:
    return service.move_options(participant_id, month)
