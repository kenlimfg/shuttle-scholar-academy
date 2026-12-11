from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from shuttle_scholar.config import DataMode
from shuttle_scholar.persistence.models import BusinessRecord, LessonRecord, MonthlyPlanRecord
from shuttle_scholar.planning.domain import PlanStatus
from shuttle_scholar.scheduling.domain import Lesson


@dataclass(frozen=True, slots=True)
class LessonListing:
    business_timezone: str
    lessons: tuple[Lesson, ...]
    data_mode: DataMode


def list_lessons(session: Session, business_id: str, data_mode: DataMode) -> LessonListing:
    business = session.get(BusinessRecord, business_id)
    if business is None:
        raise ValueError("The authenticated business does not exist.")
    records = session.scalars(
        select(LessonRecord)
        .outerjoin(
            MonthlyPlanRecord,
            (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
            & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
        )
        .where(LessonRecord.business_id == business_id)
        .where(
            or_(
                LessonRecord.monthly_plan_id.is_(None),
                and_(
                    or_(
                        MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value,
                        LessonRecord.is_one_off.is_(True),
                    ),
                    LessonRecord.source_active.is_(True),
                    LessonRecord.is_closed.is_(False),
                ),
            )
        )
        .order_by(LessonRecord.starts_at, LessonRecord.id)
    )
    return LessonListing(
        business_timezone=business.timezone,
        lessons=tuple(
            Lesson(
                id=record.id,
                title=record.title,
                starts_at=record.starts_at,
                ends_at=record.ends_at,
                venue_name=record.venue_name,
                participant_count=record.participant_count,
            )
            for record in records
        ),
        data_mode=data_mode,
    )
