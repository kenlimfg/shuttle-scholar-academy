from typing import Annotated

from fastapi import APIRouter, Depends, Query

from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.lesson_resources.domain import ResourceKind
from shuttle_scholar.lesson_resources.schemas import (
    ConfirmedResourcesEditor,
    ConfirmedResourcesRequest,
    LessonSummary,
    ResourcesRequest,
    ResourcesResponse,
)
from shuttle_scholar.lesson_resources.service import LessonResourcesService
from shuttle_scholar.management.schemas import CollectionResponse

router = APIRouter(tags=["lesson resources"])


def get_resources_service(
    session: DatabaseSession, identity: CurrentIdentity
) -> LessonResourcesService:
    return LessonResourcesService(session, identity)


ResourcesService = Annotated[LessonResourcesService, Depends(get_resources_service)]


@router.get("/lesson-resources")
def list_lessons(
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    service: ResourcesService,
) -> CollectionResponse[LessonSummary]:
    return CollectionResponse(items=service.list_lessons(month))


@router.get("/lessons/{lesson_id}/resources")
def read_resources(lesson_id: str, service: ResourcesService) -> ResourcesResponse:
    return service.read(lesson_id)


@router.put("/lessons/{lesson_id}/resources")
def replace_resources(
    lesson_id: str, body: ResourcesRequest, service: ResourcesService
) -> ResourcesResponse:
    return service.replace(lesson_id, body)


@router.get("/lessons/{lesson_id}/confirmed-resources")
def read_confirmed_resources(
    lesson_id: str, kind: ResourceKind, service: ResourcesService
) -> ConfirmedResourcesEditor:
    return service.confirmed_editor(lesson_id, kind)


@router.put("/lessons/{lesson_id}/confirmed-resources", status_code=204)
def save_confirmed_resources(
    lesson_id: str, body: ConfirmedResourcesRequest, service: ResourcesService
) -> None:
    service.save_confirmed(lesson_id, body)
