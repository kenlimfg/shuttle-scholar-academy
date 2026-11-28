from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm.exc import StaleDataError

from shuttle_scholar.attendance.domain import BookingStatus
from shuttle_scholar.lesson_resources.lifecycle import ResourceAllocationLifecycle
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import (
    BillingFrequency,
    CatalogConflict,
    CatalogNotFound,
    StaleCatalogVersion,
)
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ClassTypeRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    RecurringSlotRecord,
    StudentEnrolmentRecord,
    StudentRecord,
    VenueRecord,
)
from shuttle_scholar.planning.domain import (
    LessonClock,
    LessonTimes,
    PlanningMonth,
    PlanningValidationError,
    PlanStatus,
)
from shuttle_scholar.planning.schemas import (
    ClosuresRequest,
    MonthlyLessonResponse,
    MonthlyPlanResponse,
    ParticipantResponse,
    SelectionsRequest,
)


@dataclass(frozen=True, slots=True)
class PreparedOccurrence:
    slot: RecurringSlotRecord
    class_type: ClassTypeRecord
    venue: VenueRecord | None
    local_date: date
    times: LessonTimes
    students: tuple[StudentRecord, ...]


class MonthlyPlanningService(OwnerCatalogAccess):
    def read(self, month: str) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        lessons, participants = self._plan_rows(plan)
        return self._response(plan, lessons, participants)

    def generate(self, month: str, version: int | None) -> MonthlyPlanResponse:
        planning_month = PlanningMonth.parse(month)
        plan = self._find_plan(month)
        if plan is not None and version is None:
            saved_lessons, saved_participants = self._plan_rows(plan)
            return self._response(plan, saved_lessons, saved_participants)
        if version is not None:
            if plan is None:
                raise CatalogNotFound("Monthly plan not found.")
            self._check_editable(plan, version)
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        prepared = self._prepare_occurrences(planning_month, business.timezone)
        if plan is None:
            plan = MonthlyPlanRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                month=month,
                version=1,
                status=PlanStatus.DRAFT.value,
                business_timezone=business.timezone,
                currency=business.currency,
            )
            self.session.add(plan)
            lessons: list[LessonRecord] = []
            participants: list[LessonParticipantRecord] = []
        else:
            lessons, participants = self._plan_rows(plan)
            plan.business_timezone = business.timezone
            plan.currency = business.currency
            self._advance_version(plan)
        self._flush()
        self._reconcile(plan, lessons, participants, prepared)
        self._update_counts(lessons, participants)
        return self._finish(plan, lessons, participants)

    def select_dates(self, month: str, request: SelectionsRequest) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_editable(plan, request.version)
        lessons, participants = self._plan_rows(plan)
        by_selection = {(record.lesson_id, record.student_id): record for record in participants}
        changes: list[tuple[LessonParticipantRecord, bool]] = []
        for selection in request.selections:
            record = by_selection.get((selection.lesson_id, selection.student_id))
            if record is None:
                raise CatalogNotFound(
                    "A selected lesson/student does not belong to this monthly plan."
                )
            changes.append((record, selection.included))
        self._advance_version(plan)
        for record, included in changes:
            record.included = included
        self._update_counts(lessons, participants)
        return self._finish(plan, lessons, participants)

    def close_dates(self, month: str, request: ClosuresRequest) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_editable(plan, request.version)
        planning_month = PlanningMonth.parse(month)
        if request.start_date > request.end_date:
            raise PlanningValidationError("The closure start date must not be after its end date.")
        if not planning_month.contains(request.start_date) or not planning_month.contains(
            request.end_date
        ):
            raise PlanningValidationError("Both closure dates must be within the selected month.")
        if request.recurring_slot_id is not None:
            self.record(RecurringSlotRecord, request.recurring_slot_id)
        lessons, participants = self._plan_rows(plan)
        changes = [
            lesson
            for lesson in lessons
            if lesson.local_date is not None
            and request.start_date <= lesson.local_date <= request.end_date
            and (
                request.recurring_slot_id is None
                or lesson.recurring_slot_id == request.recurring_slot_id
            )
        ]
        self._advance_version(plan)
        ResourceAllocationLifecycle.require_reconfirmation(
            self.session,
            self.business_id,
            [lesson.id for lesson in changes if lesson.is_closed != request.closed],
        )
        for lesson in changes:
            lesson.is_closed = request.closed
        self._update_counts(lessons, participants)
        return self._finish(plan, lessons, participants)

    def confirm(self, month: str, version: int) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_editable(plan, version)
        lessons, participants = self._plan_rows(plan)
        plan.status = PlanStatus.CONFIRMED.value
        self._advance_version(plan)
        return self._finish(plan, lessons, participants)

    def _find_plan(self, month: str) -> MonthlyPlanRecord | None:
        return self.session.scalar(
            select(MonthlyPlanRecord).where(
                MonthlyPlanRecord.business_id == self.business_id,
                MonthlyPlanRecord.month == month,
            )
        )

    def _required_plan(self, month: str) -> MonthlyPlanRecord:
        PlanningMonth.parse(month)
        plan = self._find_plan(month)
        if plan is None:
            raise CatalogNotFound("Monthly plan not found.")
        return plan

    @staticmethod
    def _check_editable(plan: MonthlyPlanRecord, version: int) -> None:
        if plan.version != version:
            raise StaleCatalogVersion(STALE_RECORD)
        if plan.status != PlanStatus.DRAFT.value:
            raise CatalogConflict("This monthly plan is confirmed and cannot be edited.")

    @staticmethod
    def _advance_version(plan: MonthlyPlanRecord) -> None:
        plan.version += 1
        plan.updated_at = datetime.now(UTC)

    def _plan_rows(
        self, plan: MonthlyPlanRecord
    ) -> tuple[list[LessonRecord], list[LessonParticipantRecord]]:
        lessons = list(
            self.session.scalars(
                select(LessonRecord).where(
                    LessonRecord.business_id == self.business_id,
                    LessonRecord.monthly_plan_id == plan.id,
                )
            )
        )
        participants = list(
            self.session.scalars(
                select(LessonParticipantRecord)
                .join(
                    LessonRecord,
                    (LessonRecord.id == LessonParticipantRecord.lesson_id)
                    & (LessonRecord.business_id == LessonParticipantRecord.business_id),
                )
                .where(
                    LessonParticipantRecord.business_id == self.business_id,
                    LessonRecord.monthly_plan_id == plan.id,
                )
            )
        )
        return lessons, participants

    def _prepare_occurrences(
        self, month: PlanningMonth, timezone_name: str
    ) -> list[PreparedOccurrence]:
        clock = LessonClock(timezone_name)
        students_by_slot: dict[str, list[StudentRecord]] = {}
        enrolments = self.session.execute(
            select(StudentEnrolmentRecord.recurring_slot_id, StudentRecord)
            .join(
                StudentRecord,
                (StudentRecord.id == StudentEnrolmentRecord.student_id)
                & (StudentRecord.business_id == StudentEnrolmentRecord.business_id),
            )
            .where(
                StudentEnrolmentRecord.business_id == self.business_id,
                StudentEnrolmentRecord.is_active.is_(True),
                StudentRecord.is_active.is_(True),
            )
        )
        for slot_id, student in enrolments:
            students_by_slot.setdefault(slot_id, []).append(student)
        sources = self.session.execute(
            select(RecurringSlotRecord, ClassTypeRecord, VenueRecord)
            .join(
                ClassTypeRecord,
                (ClassTypeRecord.id == RecurringSlotRecord.class_type_id)
                & (ClassTypeRecord.business_id == RecurringSlotRecord.business_id),
            )
            .outerjoin(
                VenueRecord,
                (VenueRecord.id == RecurringSlotRecord.venue_id)
                & (VenueRecord.business_id == RecurringSlotRecord.business_id),
            )
            .where(
                RecurringSlotRecord.business_id == self.business_id,
                RecurringSlotRecord.is_active.is_(True),
                ClassTypeRecord.is_active.is_(True),
                or_(VenueRecord.id.is_(None), VenueRecord.is_active.is_(True)),
            )
        )
        prepared: list[PreparedOccurrence] = []
        for slot, class_type, venue in sources:
            for local_date in month.dates_for_weekday(slot.weekday):
                prepared.append(
                    PreparedOccurrence(
                        slot=slot,
                        class_type=class_type,
                        venue=venue,
                        local_date=local_date,
                        times=clock.lesson_times(
                            local_date, slot.start_time, slot.duration_minutes
                        ),
                        students=tuple(students_by_slot.get(slot.id, [])),
                    )
                )
        return prepared

    def _reconcile(
        self,
        plan: MonthlyPlanRecord,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
        prepared: list[PreparedOccurrence],
    ) -> None:
        resource_context = {
            lesson.id: (lesson.starts_at, lesson.ends_at, lesson.venue_id, lesson.source_active)
            for lesson in lessons
        }
        existing_lessons = {
            (lesson.recurring_slot_id, lesson.local_date): lesson for lesson in lessons
        }
        existing_participants = {
            (record.lesson_id, record.student_id): record for record in participants
        }
        for existing_lesson in lessons:
            existing_lesson.source_active = False
        for existing_participant in participants:
            existing_participant.source_active = False
        resolved: list[tuple[LessonRecord, PreparedOccurrence]] = []
        for occurrence in prepared:
            lesson = existing_lessons.get((occurrence.slot.id, occurrence.local_date))
            if lesson is None:
                lesson = LessonRecord(
                    id=str(uuid4()),
                    business_id=self.business_id,
                    monthly_plan_id=plan.id,
                    recurring_slot_id=occurrence.slot.id,
                    local_date=occurrence.local_date,
                    participant_count=0,
                    is_closed=False,
                )
                self.session.add(lesson)
                lessons.append(lesson)
            self._snapshot_lesson(lesson, occurrence)
            resolved.append((lesson, occurrence))
        ResourceAllocationLifecycle.require_reconfirmation(
            self.session,
            self.business_id,
            [
                lesson.id
                for lesson in lessons
                if lesson.id in resource_context
                and resource_context[lesson.id]
                != (lesson.starts_at, lesson.ends_at, lesson.venue_id, lesson.source_active)
            ],
        )
        self._flush()
        for lesson, occurrence in resolved:
            for student in occurrence.students:
                participant = existing_participants.get((lesson.id, student.id))
                if participant is None:
                    participant = LessonParticipantRecord(
                        id=str(uuid4()),
                        business_id=self.business_id,
                        lesson_id=lesson.id,
                        student_id=student.id,
                        included=True,
                        booking_status=BookingStatus.BOOKED.value,
                    )
                    self.session.add(participant)
                    participants.append(participant)
                participant.student_name = student.name
                participant.billing_frequency = student.billing_frequency
                participant.source_active = True
                participant.fee_amount_minor = lesson.fee_amount_minor
                participant.fee_unit = lesson.fee_unit or "lesson"
                participant.fee_scope = lesson.fee_scope or "student"
                participant.fee_currency = plan.currency
                participant.fee_duration_minutes = int(
                    (lesson.ends_at - lesson.starts_at).total_seconds() // 60
                )

    @staticmethod
    def _snapshot_lesson(lesson: LessonRecord, occurrence: PreparedOccurrence) -> None:
        lesson.title = occurrence.slot.name
        lesson.starts_at = occurrence.times.starts_at
        lesson.ends_at = occurrence.times.ends_at
        lesson.venue_name = occurrence.venue.name if occurrence.venue is not None else None
        lesson.venue_id = occurrence.venue.id if occurrence.venue is not None else None
        lesson.class_type_name = occurrence.class_type.name
        lesson.fee_amount_minor = occurrence.class_type.fee_amount_minor
        lesson.fee_unit = occurrence.class_type.fee_unit
        lesson.fee_scope = occurrence.class_type.fee_scope
        lesson.players_per_court = occurrence.class_type.players_per_court
        lesson.players_per_coach = occurrence.class_type.players_per_coach
        lesson.source_active = True

    @staticmethod
    def _update_counts(
        lessons: list[LessonRecord], participants: list[LessonParticipantRecord]
    ) -> None:
        counts: dict[str, int] = {}
        for participant in participants:
            if (
                participant.source_active
                and (participant.included or participant.operational_added)
                and participant.booking_status == BookingStatus.BOOKED.value
            ):
                counts[participant.lesson_id] = counts.get(participant.lesson_id, 0) + 1
        for lesson in lessons:
            lesson.participant_count = (
                counts.get(lesson.id, 0) if lesson.source_active and not lesson.is_closed else 0
            )

    def _finish(
        self,
        plan: MonthlyPlanRecord,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
    ) -> MonthlyPlanResponse:
        for lesson in lessons:
            lesson.resource_version += 1
            lesson.attendance_version += 1
        ResourceAllocationLifecycle.validate_estimates(self.session, self.business_id, lessons)
        self._flush()
        response = self._response(plan, lessons, participants)
        self.commit()
        return response

    def _flush(self) -> None:
        try:
            self.session.flush()
        except StaleDataError as error:
            self.session.rollback()
            raise StaleCatalogVersion(STALE_RECORD) from error

    @staticmethod
    def _response(
        plan: MonthlyPlanRecord,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
    ) -> MonthlyPlanResponse:
        by_lesson: dict[str, list[LessonParticipantRecord]] = {}
        for participant in participants:
            by_lesson.setdefault(participant.lesson_id, []).append(participant)
        lesson_responses: list[MonthlyLessonResponse] = []
        for lesson in sorted(lessons, key=lambda item: (item.starts_at, item.id)):
            lesson_open = lesson.source_active and not lesson.is_closed
            participant_responses = [
                ParticipantResponse(
                    id=record.id,
                    student_id=record.student_id,
                    student_name=record.student_name,
                    billing_frequency=BillingFrequency(record.billing_frequency),
                    source_active=record.source_active,
                    included=record.included,
                    effective_included=(
                        lesson_open
                        and record.source_active
                        and (record.included or record.operational_added)
                        and record.booking_status == BookingStatus.BOOKED.value
                    ),
                )
                for record in sorted(
                    by_lesson.get(lesson.id, []),
                    key=lambda item: (item.student_name.casefold(), item.id),
                )
            ]
            lesson_responses.append(
                MonthlyLessonResponse.model_validate(lesson).model_copy(
                    update={"participants": participant_responses}
                )
            )
        return MonthlyPlanResponse.model_validate(plan).model_copy(
            update={"lessons": lesson_responses}
        )
