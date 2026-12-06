from typing import Annotated

from fastapi import APIRouter, Depends

from shuttle_scholar.auth.dependencies import CurrentIdentity, DatabaseSession
from shuttle_scholar.management.participation_types import ParticipationTypeService
from shuttle_scholar.management.recurring import RecurringSlotService
from shuttle_scholar.management.resources import ResourceService
from shuttle_scholar.management.schemas import (
    ClassTypeFields,
    ClassTypeResponse,
    ClassTypeUpdate,
    CoachFields,
    CoachResponse,
    CoachUpdate,
    CollectionResponse,
    CourtFields,
    CourtResponse,
    CourtUpdate,
    ParticipationTypeFields,
    ParticipationTypeResponse,
    ParticipationTypeUpdate,
    RecurringSlotFields,
    RecurringSlotResponse,
    RecurringSlotUpdate,
    StudentFields,
    StudentResponse,
    StudentUpdate,
    VenueFields,
    VenueResponse,
    VenueUpdate,
)
from shuttle_scholar.management.students import StudentService
from shuttle_scholar.persistence.models import ParticipationTypeRecord

router = APIRouter(tags=["management"])


def get_resources(session: DatabaseSession, identity: CurrentIdentity) -> ResourceService:
    return ResourceService(session, identity)


def get_students(session: DatabaseSession, identity: CurrentIdentity) -> StudentService:
    return StudentService(session, identity)


def get_slots(session: DatabaseSession, identity: CurrentIdentity) -> RecurringSlotService:
    return RecurringSlotService(session, identity)


Resources = Annotated[ResourceService, Depends(get_resources)]
Students = Annotated[StudentService, Depends(get_students)]
Slots = Annotated[RecurringSlotService, Depends(get_slots)]


def get_participation_types(
    session: DatabaseSession, identity: CurrentIdentity
) -> ParticipationTypeService:
    return ParticipationTypeService(session, identity)


ParticipationTypes = Annotated[ParticipationTypeService, Depends(get_participation_types)]


@router.get("/participation-types")
def list_participation_types(
    service: ParticipationTypes, include_inactive: bool = False
) -> CollectionResponse[ParticipationTypeResponse]:
    return CollectionResponse(
        items=[
            ParticipationTypeResponse.model_validate(record)
            for record in service.records(ParticipationTypeRecord, include_inactive)
        ]
    )


@router.get("/participation-types/{record_id}")
def get_participation_type(
    record_id: str, service: ParticipationTypes
) -> ParticipationTypeResponse:
    return ParticipationTypeResponse.model_validate(
        service.record(ParticipationTypeRecord, record_id)
    )


@router.post("/participation-types", status_code=201)
def create_participation_type(
    body: ParticipationTypeFields, service: ParticipationTypes
) -> ParticipationTypeResponse:
    return ParticipationTypeResponse.model_validate(service.create(body))


@router.put("/participation-types/{record_id}")
def update_participation_type(
    record_id: str, body: ParticipationTypeUpdate, service: ParticipationTypes
) -> ParticipationTypeResponse:
    return ParticipationTypeResponse.model_validate(service.update(record_id, body))


@router.get("/students")
def list_students(
    service: Students, include_inactive: bool = False
) -> CollectionResponse[StudentResponse]:
    return CollectionResponse(
        items=[
            StudentResponse.from_record(record, service.slot_ids(record.id))
            for record in service.list_students(include_inactive)
        ]
    )


@router.get("/students/{record_id}")
def get_student(record_id: str, service: Students) -> StudentResponse:
    record = service.get_student(record_id)
    return StudentResponse.from_record(record, service.slot_ids(record.id))


@router.post("/students", status_code=201)
def create_student(body: StudentFields, service: Students) -> StudentResponse:
    return StudentResponse.from_record(
        service.create_student(body), sorted(body.recurring_slot_ids)
    )


@router.put("/students/{record_id}")
def update_student(record_id: str, body: StudentUpdate, service: Students) -> StudentResponse:
    return StudentResponse.from_record(
        service.update_student(record_id, body), sorted(body.recurring_slot_ids)
    )


@router.get("/class-types")
def list_class_types(
    service: Resources, include_inactive: bool = False
) -> CollectionResponse[ClassTypeResponse]:
    currency = service.currency
    return CollectionResponse(
        items=[
            ClassTypeResponse.from_record(record, currency)
            for record in service.list_class_types(include_inactive)
        ]
    )


@router.get("/class-types/{record_id}")
def get_class_type(record_id: str, service: Resources) -> ClassTypeResponse:
    return ClassTypeResponse.from_record(service.get_class_type(record_id), service.currency)


@router.post("/class-types", status_code=201)
def create_class_type(body: ClassTypeFields, service: Resources) -> ClassTypeResponse:
    currency = service.currency
    return ClassTypeResponse.from_record(service.create_class_type(body), currency)


@router.put("/class-types/{record_id}")
def update_class_type(
    record_id: str, body: ClassTypeUpdate, service: Resources
) -> ClassTypeResponse:
    currency = service.currency
    return ClassTypeResponse.from_record(service.update_class_type(record_id, body), currency)


@router.get("/venues")
def list_venues(
    service: Resources, include_inactive: bool = False
) -> CollectionResponse[VenueResponse]:
    return CollectionResponse(
        items=[
            VenueResponse.model_validate(record) for record in service.list_venues(include_inactive)
        ]
    )


@router.get("/venues/{record_id}")
def get_venue(record_id: str, service: Resources) -> VenueResponse:
    return VenueResponse.model_validate(service.get_venue(record_id))


@router.post("/venues", status_code=201)
def create_venue(body: VenueFields, service: Resources) -> VenueResponse:
    return VenueResponse.model_validate(service.create_venue(body))


@router.put("/venues/{record_id}")
def update_venue(record_id: str, body: VenueUpdate, service: Resources) -> VenueResponse:
    return VenueResponse.model_validate(service.update_venue(record_id, body))


@router.get("/courts")
def list_courts(
    service: Resources, include_inactive: bool = False
) -> CollectionResponse[CourtResponse]:
    currency = service.currency
    return CollectionResponse(
        items=[
            CourtResponse.from_record(record, currency)
            for record in service.list_courts(include_inactive)
        ]
    )


@router.get("/courts/{record_id}")
def get_court(record_id: str, service: Resources) -> CourtResponse:
    return CourtResponse.from_record(service.get_court(record_id), service.currency)


@router.post("/courts", status_code=201)
def create_court(body: CourtFields, service: Resources) -> CourtResponse:
    currency = service.currency
    return CourtResponse.from_record(service.create_court(body), currency)


@router.put("/courts/{record_id}")
def update_court(record_id: str, body: CourtUpdate, service: Resources) -> CourtResponse:
    currency = service.currency
    return CourtResponse.from_record(service.update_court(record_id, body), currency)


@router.get("/coaches")
def list_coaches(
    service: Resources, include_inactive: bool = False
) -> CollectionResponse[CoachResponse]:
    currency = service.currency
    return CollectionResponse(
        items=[
            CoachResponse.from_record(record, currency)
            for record in service.list_coaches(include_inactive)
        ]
    )


@router.get("/coaches/{record_id}")
def get_coach(record_id: str, service: Resources) -> CoachResponse:
    return CoachResponse.from_record(service.get_coach(record_id), service.currency)


@router.post("/coaches", status_code=201)
def create_coach(body: CoachFields, service: Resources) -> CoachResponse:
    currency = service.currency
    return CoachResponse.from_record(service.create_coach(body), currency)


@router.put("/coaches/{record_id}")
def update_coach(record_id: str, body: CoachUpdate, service: Resources) -> CoachResponse:
    currency = service.currency
    return CoachResponse.from_record(service.update_coach(record_id, body), currency)


@router.get("/recurring-slots")
def list_slots(
    service: Slots, include_inactive: bool = False
) -> CollectionResponse[RecurringSlotResponse]:
    return CollectionResponse(
        items=[
            RecurringSlotResponse.model_validate(record)
            for record in service.list_slots(include_inactive)
        ]
    )


@router.get("/recurring-slots/{record_id}")
def get_slot(record_id: str, service: Slots) -> RecurringSlotResponse:
    return RecurringSlotResponse.model_validate(service.get_slot(record_id))


@router.post("/recurring-slots", status_code=201)
def create_slot(body: RecurringSlotFields, service: Slots) -> RecurringSlotResponse:
    return RecurringSlotResponse.model_validate(service.create_slot(body))


@router.put("/recurring-slots/{record_id}")
def update_slot(record_id: str, body: RecurringSlotUpdate, service: Slots) -> RecurringSlotResponse:
    return RecurringSlotResponse.model_validate(service.update_slot(record_id, body))
