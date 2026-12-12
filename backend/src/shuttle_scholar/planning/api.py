from typing import Annotated

from fastapi import APIRouter, Depends, Path

from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.planning.schemas import (
    ClosuresRequest,
    GenerateRequest,
    MonthlyPlanResponse,
    OneDateRequest,
    OneDateResponse,
    PlannedCourtsRequest,
    ReplyRequest,
    SelectionsRequest,
    VersionRequest,
)
from shuttle_scholar.planning.service import MonthlyPlanningService

router = APIRouter(prefix="/monthly-plans", tags=["monthly planning"])
MonthPath = Annotated[str, Path(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]


def get_planning_service(
    session: DatabaseSession, identity: CurrentIdentity
) -> MonthlyPlanningService:
    return MonthlyPlanningService(session, identity)


PlanningService = Annotated[MonthlyPlanningService, Depends(get_planning_service)]


@router.get("/{month}")
def read_plan(month: MonthPath, service: PlanningService) -> MonthlyPlanResponse:
    return service.read(month)


@router.post("/{month}/generate")
def generate_plan(
    month: MonthPath, body: GenerateRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.generate(month, body.version)


@router.put("/{month}/selections")
def select_dates(
    month: MonthPath, body: SelectionsRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.select_dates(month, body)


@router.put("/{month}/replies")
def record_reply(
    month: MonthPath, body: ReplyRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.record_reply(month, body)


@router.post("/{month}/lessons", status_code=201)
def add_one_date_lesson(
    month: MonthPath, body: OneDateRequest, service: PlanningService
) -> OneDateResponse:
    return service.add_one_date_lesson(month, body)


@router.put("/{month}/closures")
def close_dates(
    month: MonthPath, body: ClosuresRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.close_dates(month, body)


@router.post("/{month}/confirm")
def confirm_plan(
    month: MonthPath, body: VersionRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.confirm(month, body.version)


@router.post("/{month}/reopen")
def reopen_plan(
    month: MonthPath, body: VersionRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.reopen(month, body.version)


@router.post("/{month}/discard-revision")
def discard_revision(
    month: MonthPath, body: VersionRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.discard_revision(month, body.version)


@router.put("/{month}/lessons/{lesson_id}/courts")
def record_planned_courts(
    month: MonthPath, lesson_id: str, body: PlannedCourtsRequest, service: PlanningService
) -> MonthlyPlanResponse:
    return service.record_courts(month, lesson_id, body)
