from calendar import monthrange
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from shuttle_scholar.auth.domain import SessionIdentity, UserRole
from shuttle_scholar.config import DataMode
from shuttle_scholar.lesson_resources.domain import AssignmentStatus, required_resources
from shuttle_scholar.management.domain import CatalogNotFound
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    LessonRecord,
    LessonResourceRecord,
    MonthlyPlanRecord,
)
from shuttle_scholar.planning.domain import PlanningMonth, PlanStatus
from shuttle_scholar.reporting.schemas import CurrencyFigures, LessonFigures
from shuttle_scholar.reporting.service import ReportingService


class CalendarLesson(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    participant_count: int
    local_date: date
    time_zone: str
    workflow_month: str | None
    figures: list[LessonFigures] | None
    coach_names: list[str]
    court_names: list[str]
    courts_short: int | None
    coaches_short: int | None


class CalendarDay(BaseModel):
    date: date
    lesson_count: int
    participant_count: int
    # A legacy lesson makes this day's financial total unknown, including mixed days.
    figures: list[CurrencyFigures] | None


class CalendarResponse(BaseModel):
    month: str
    today: date
    plan_status: PlanStatus | None
    data_mode: DataMode
    business_timezone: str
    lesson_count: int
    lessons: list[CalendarLesson]
    days: list[CalendarDay]


class CalendarService:
    def __init__(self, session: Session, identity: SessionIdentity, data_mode: DataMode) -> None:
        self.session = session
        self.identity = identity
        self.data_mode = data_mode

    def read(self, month: str | None) -> CalendarResponse:
        business = self.session.get(BusinessRecord, self.identity.user.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        today = datetime.now(UTC).astimezone(ZoneInfo(business.timezone)).date()
        selected_month = today.isoformat()[:7] if month is None else month
        planning_month = PlanningMonth.parse(selected_month)
        first = date(planning_month.year, planning_month.month, 1)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        owner = self.identity.user.role == UserRole.OWNER
        records = self.session.execute(
            select(LessonRecord, MonthlyPlanRecord)
            .outerjoin(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonRecord.business_id == business.id,
                or_(
                    LessonRecord.monthly_plan_id.is_(None),
                    and_(
                        or_(
                            MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value,
                            LessonRecord.is_one_off.is_(True),
                        ),
                        LessonRecord.local_date.between(first, last),
                        LessonRecord.source_active.is_(True),
                        LessonRecord.is_closed.is_(False),
                    ),
                ),
            )
            .order_by(LessonRecord.starts_at, LessonRecord.id)
        )
        lessons: list[CalendarLesson] = []
        planned: dict[str, LessonRecord] = {}
        for record, plan in records:
            time_zone = plan.business_timezone if plan is not None else business.timezone
            local_date = (
                record.local_date
                if plan is not None and record.local_date is not None
                else record.starts_at.astimezone(ZoneInfo(time_zone)).date()
            )
            if planning_month.contains(local_date):
                if plan is not None:
                    planned[record.id] = record
                lessons.append(
                    CalendarLesson(
                        id=record.id,
                        title=record.title,
                        starts_at=record.starts_at,
                        ends_at=record.ends_at,
                        venue_name=record.venue_name,
                        participant_count=record.participant_count,
                        local_date=local_date,
                        time_zone=time_zone,
                        workflow_month=plan.month if plan is not None else None,
                        figures=None,
                        coach_names=[],
                        court_names=[],
                        courts_short=None,
                        coaches_short=None,
                    )
                )
        day_figures: dict[date, list[CurrencyFigures]] = {}
        if planned:
            self._add_resource_summaries(lessons, planned, owner)
        if owner and planned:
            report = ReportingService(self.session, self.identity).read(selected_month)
            lesson_figures: dict[str, list[LessonFigures]] = {}
            for figure in report.lessons:
                lesson_figures.setdefault(figure.lesson_id, []).append(figure)
            for lesson in lessons:
                lesson.figures = lesson_figures.get(lesson.id)
            day_figures = {day.date: day.figures for day in report.days}
        lessons_by_date: dict[date, list[CalendarLesson]] = {}
        for lesson in lessons:
            lessons_by_date.setdefault(lesson.local_date, []).append(lesson)
        month_plan = (
            self.session.scalar(
                select(MonthlyPlanRecord).where(
                    MonthlyPlanRecord.business_id == business.id,
                    MonthlyPlanRecord.month == selected_month,
                    MonthlyPlanRecord.draft_prepared.is_(True),
                )
            )
            if owner
            else None
        )
        return CalendarResponse(
            month=selected_month,
            today=today,
            plan_status=(
                PlanStatus.DRAFT
                if month_plan.revision is not None
                else PlanStatus(month_plan.status)
            )
            if month_plan
            else None,
            data_mode=self.data_mode,
            business_timezone=business.timezone,
            lesson_count=len(lessons),
            lessons=lessons,
            days=[
                CalendarDay(
                    date=day,
                    lesson_count=len(day_lessons),
                    participant_count=sum(lesson.participant_count for lesson in day_lessons),
                    figures=(
                        day_figures.get(day)
                        if all(lesson.figures is not None for lesson in day_lessons)
                        else None
                    ),
                )
                for day, day_lessons in sorted(lessons_by_date.items())
            ],
        )

    def _add_resource_summaries(
        self, lessons: list[CalendarLesson], planned: dict[str, LessonRecord], owner: bool
    ) -> None:
        assignments = self.session.execute(
            select(
                LessonResourceRecord.lesson_id,
                LessonResourceRecord.coach_id,
                LessonResourceRecord.name,
            )
            .where(
                LessonResourceRecord.business_id == self.identity.user.business_id,
                LessonResourceRecord.lesson_id.in_(planned.keys()),
                LessonResourceRecord.status == AssignmentStatus.CONFIRMED.value,
            )
            .order_by(LessonResourceRecord.name, LessonResourceRecord.id)
        )
        coaches: dict[str, list[str]] = {}
        courts: dict[str, list[str]] = {}
        for lesson_id, coach_id, name in assignments:
            if coach_id is not None:
                coaches.setdefault(lesson_id, []).append(name)
            else:
                courts.setdefault(lesson_id, []).append(name)
        for lesson in lessons:
            source = planned.get(lesson.id)
            if source is None:
                continue
            lesson.coach_names = coaches.get(lesson.id, [])
            lesson.court_names = courts.get(lesson.id, [])
            if owner:
                required_courts = required_resources(
                    lesson.participant_count,
                    source.players_per_court_override or source.players_per_court,
                )
                required_coaches = required_resources(
                    lesson.participant_count,
                    source.players_per_coach_override or source.players_per_coach,
                )
                if required_courts is not None:
                    lesson.courts_short = max(0, required_courts - len(lesson.court_names))
                if required_coaches is not None:
                    lesson.coaches_short = max(0, required_coaches - len(lesson.coach_names))
