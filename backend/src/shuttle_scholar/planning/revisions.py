from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.lesson_resources.domain import AssignmentStatus
from shuttle_scholar.management.domain import CatalogConflict
from shuttle_scholar.persistence.models import (
    CourtRecord,
    LessonRecord,
    LessonResourceRecord,
    MonthlyPlanRecord,
    VenueRecord,
)
from shuttle_scholar.planning.schemas import MonthlyCourtChoice


class ClosureChange(BaseModel):
    closed: bool
    resource_version: int
    attendance_version: int


class CourtChange(BaseModel):
    original_ids: list[str]
    selected_ids: list[str]


class PlanRevision(BaseModel):
    # Persist only deliberate changes. Independent calendar work must not be replayed/reverted.
    selections: dict[str, bool] = Field(default_factory=dict)
    replies: dict[str, bool] = Field(default_factory=dict)
    closures: dict[str, ClosureChange] = Field(default_factory=dict)
    courts: dict[str, CourtChange] = Field(default_factory=dict)

    @classmethod
    def read(cls, plan: MonthlyPlanRecord) -> "PlanRevision":
        return cls.model_validate(plan.revision or {})

    def is_closed(self, lesson: LessonRecord) -> bool:
        change = self.closures.get(lesson.id)
        return change.closed if change else lesson.is_closed

    def set_closure(self, lesson: LessonRecord, closed: bool) -> None:
        if closed == lesson.is_closed:
            self.closures.pop(lesson.id, None)
        elif lesson.id not in self.closures:
            self.closures[lesson.id] = ClosureChange(
                closed=closed,
                resource_version=lesson.resource_version,
                attendance_version=lesson.attendance_version,
            )

    def set_courts(self, lesson_id: str, current: list[str], requested: list[str]) -> None:
        if set(requested) == set(current):
            self.courts.pop(lesson_id, None)
            return
        # An explicit edit against the latest plan version can resolve a court conflict.
        self.courts[lesson_id] = CourtChange(original_ids=current, selected_ids=requested)

    @staticmethod
    def stage_flag(flags: dict[str, bool], key: str, original: bool, desired: bool) -> None:
        if original == desired:
            flags.pop(key, None)
        else:
            flags[key] = desired


class MonthlyCourts:
    """Look up confirmed arrangements and eligible choices in two queries per month."""

    def __init__(self, session: Session, plan: MonthlyPlanRecord) -> None:
        self.courts = list(
            session.execute(
                select(CourtRecord, VenueRecord)
                .join(
                    VenueRecord,
                    (VenueRecord.id == CourtRecord.venue_id)
                    & (VenueRecord.business_id == CourtRecord.business_id),
                )
                .where(CourtRecord.business_id == plan.business_id)
                .order_by(VenueRecord.name, CourtRecord.name, CourtRecord.id)
            )
        )
        self.confirmed: dict[str, list[str]] = {}
        assignments = session.execute(
            select(LessonResourceRecord.lesson_id, LessonResourceRecord.court_id)
            .join(
                LessonRecord,
                (LessonRecord.id == LessonResourceRecord.lesson_id)
                & (LessonRecord.business_id == LessonResourceRecord.business_id),
            )
            .where(
                LessonRecord.monthly_plan_id == plan.id,
                LessonRecord.business_id == plan.business_id,
                LessonResourceRecord.status == AssignmentStatus.CONFIRMED.value,
                LessonResourceRecord.court_id.is_not(None),
            )
            .order_by(LessonResourceRecord.name, LessonResourceRecord.id)
        )
        for lesson_id, court_id in assignments:
            if court_id is not None:
                self.confirmed.setdefault(lesson_id, []).append(court_id)

    def choices(
        self, lesson: LessonRecord, staged: list[str] | None = None
    ) -> list[MonthlyCourtChoice]:
        existing = self.confirmed.get(lesson.id, [])
        result: list[MonthlyCourtChoice] = []
        for court, venue in self.courts:
            eligible = (
                court.is_active
                and venue.is_active
                and (lesson.venue_id is None or lesson.venue_id == venue.id)
            )
            if eligible or court.id in existing or (staged and court.id in staged):
                name = court.name if lesson.venue_id else f"{court.name} · {venue.name}"
                result.append(MonthlyCourtChoice(id=court.id, name=name, is_active=eligible))
        return result

    def validate(self, lesson: LessonRecord, requested: list[str]) -> None:
        if not set(requested) <= {choice.id for choice in self.choices(lesson)}:
            raise CatalogConflict("Choose active courts at this lesson’s venue.")
