from collections.abc import Sequence
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.lesson_resources.domain import AssignmentStatus, ResourceCost
from shuttle_scholar.management.domain import RateUnit
from shuttle_scholar.persistence.models import CoachRecord, LessonRecord, LessonResourceRecord


class ResourceAllocationLifecycle:
    @staticmethod
    def assign_teaching_coaches(
        session: Session, lesson: LessonRecord, coaches: Sequence[CoachRecord]
    ) -> None:
        for coach in coaches:
            session.add(
                LessonResourceRecord(
                    id=str(uuid4()),
                    business_id=lesson.business_id,
                    lesson_id=lesson.id,
                    coach_id=coach.id,
                    status=AssignmentStatus.CONFIRMED.value,
                    name=coach.name,
                    rate_amount_minor=coach.rate_amount_minor,
                    rate_unit=coach.rate_unit,
                )
            )

    @staticmethod
    def require_reconfirmation(session: Session, business_id: str, lesson_ids: list[str]) -> None:
        if not lesson_ids:
            return
        assignments = session.scalars(
            select(LessonResourceRecord).where(
                LessonResourceRecord.business_id == business_id,
                LessonResourceRecord.lesson_id.in_(lesson_ids),
            )
        )
        for assignment in assignments:
            assignment.status = AssignmentStatus.PROPOSED.value

    @staticmethod
    def validate_estimates(session: Session, business_id: str, lessons: list[LessonRecord]) -> None:
        open_lessons = {row.id: row for row in lessons if row.source_active and not row.is_closed}
        if not open_lessons:
            return
        assignments = session.scalars(
            select(LessonResourceRecord).where(
                LessonResourceRecord.business_id == business_id,
                LessonResourceRecord.lesson_id.in_(open_lessons),
            )
        )
        totals: dict[str, int] = {}
        for assignment in assignments:
            lesson = open_lessons[assignment.lesson_id]
            amount = (
                assignment.override_amount_minor
                if assignment.override_unit is not None
                else assignment.rate_amount_minor
            )
            unit = RateUnit(assignment.override_unit or assignment.rate_unit)
            estimate = ResourceCost.estimate(amount, unit, lesson.ends_at - lesson.starts_at)
            totals[lesson.id] = ResourceCost.checked(totals.get(lesson.id, 0) + (estimate or 0))
