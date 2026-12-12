import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus
from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.lesson_resources.domain import ResourceKind
from shuttle_scholar.lesson_resources.lifecycle import ResourceAllocationLifecycle
from shuttle_scholar.lesson_resources.service import LessonResourcesService
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import (
    BillingFrequency,
    CatalogConflict,
    CatalogNotFound,
    StaleCatalogVersion,
)
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ChargeRecord,
    ClassTypeRecord,
    CoachRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    RecurringSlotCoachRecord,
    RecurringSlotRecord,
    StudentEnrolmentRecord,
    StudentRecord,
    VenueRecord,
)
from shuttle_scholar.persistence.reporting_models import ExpenseRecord
from shuttle_scholar.planning.domain import (
    LessonClock,
    LessonTimes,
    PlanningMonth,
    PlanningValidationError,
    PlanStatus,
)
from shuttle_scholar.planning.revisions import MonthlyCourts, PlanRevision
from shuttle_scholar.planning.schemas import (
    ClosuresRequest,
    MonthlyLessonResponse,
    MonthlyPlanResponse,
    OneDateRequest,
    OneDateResponse,
    ParticipantResponse,
    PlannedCourtsRequest,
    ReplyRequest,
    SelectionsRequest,
)
from shuttle_scholar.reconciliation.ledger import ReconciliationLedger


@dataclass(frozen=True, slots=True)
class PreparedOccurrence:
    slot: RecurringSlotRecord
    class_type: ClassTypeRecord
    venue: VenueRecord | None
    local_date: date
    times: LessonTimes
    students: tuple[StudentRecord, ...]
    coaches: tuple[CoachRecord, ...]


class MonthlyPlanningService(OwnerCatalogAccess):
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        super().__init__(session, identity)
        self.resources = LessonResourcesService(session, identity)

    def read(self, month: str) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        lessons, participants = self._plan_rows(plan)
        return self._response(plan, lessons, participants)

    def generate(self, month: str, version: int | None) -> MonthlyPlanResponse:
        planning_month = PlanningMonth.parse(month)
        plan = self._find_plan(month)
        if plan is not None and plan.draft_prepared and version is None:
            saved_lessons, saved_participants = self._plan_rows(plan)
            return self._response(plan, saved_lessons, saved_participants)
        if version is not None:
            if plan is None:
                raise CatalogNotFound("Monthly plan not found.")
            self._check_editable(plan, version)
        if plan is None:
            plan = self._new_plan(month, draft_prepared=True)
            lessons: list[LessonRecord] = []
            participants: list[LessonParticipantRecord] = []
        else:
            lessons, participants = self._plan_rows(plan)
            plan.draft_prepared = True
            # A published one-off already uses the month's currency and timezone. Rebuilding
            # a regular draft must not change the context of that lesson or its payments.
            published_one_off = self.session.scalar(
                select(LessonRecord.id)
                .where(
                    LessonRecord.business_id == self.business_id,
                    LessonRecord.monthly_plan_id == plan.id,
                    LessonRecord.is_one_off.is_(True),
                )
                .limit(1)
            )
            if published_one_off is None:
                business = self._business()
                plan.business_timezone = business.timezone
                plan.currency = business.currency
            self._advance_version(plan)
        prepared = self._prepare_occurrences(planning_month, plan.business_timezone)
        self._flush()
        self._reconcile(plan, lessons, participants, prepared)
        self._update_counts(lessons, participants)
        return self._finish(plan, lessons, participants)

    def _business(self) -> BusinessRecord:
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        return business

    def _new_plan(self, month: str, *, draft_prepared: bool) -> MonthlyPlanRecord:
        business = self._business()
        plan = MonthlyPlanRecord(
            id=str(uuid4()),
            business_id=self.business_id,
            month=month,
            version=1,
            status=PlanStatus.DRAFT.value,
            draft_prepared=draft_prepared,
            business_timezone=business.timezone,
            currency=business.currency,
        )
        self.session.add(plan)
        self._flush()
        return plan

    def add_one_date_lesson(self, month: str, request: OneDateRequest) -> OneDateResponse:
        planning_month = PlanningMonth.parse(month)
        if not planning_month.contains(request.local_date):
            raise PlanningValidationError("Choose a date in the selected calendar month.")
        lesson_id = f"one-off-{request.request_id}"
        # A retry of a pre-upgrade lesson has no coach field in its saved fingerprint.
        payload = request.model_dump_json(exclude={"coach_ids"} if not request.coach_ids else set())
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        previous = self.session.get(LessonRecord, (lesson_id, self.business_id))
        if previous is not None:
            if previous.creation_fingerprint != fingerprint:
                raise CatalogConflict("This request has already been used for another lesson.")
            return OneDateResponse(id=lesson_id, local_date=request.local_date)
        class_type = self.reference(ClassTypeRecord, request.class_type_id)
        venue = self.reference(VenueRecord, request.venue_id) if request.venue_id else None
        students = [self.reference(StudentRecord, student_id) for student_id in request.student_ids]
        coaches = [self.reference(CoachRecord, coach_id) for coach_id in request.coach_ids]
        plan = self._find_plan(month)
        if plan is None:
            plan = self._new_plan(month, draft_prepared=False)
        else:
            self._advance_version(plan)
        times = LessonClock(plan.business_timezone).lesson_times(
            request.local_date, request.start_time, request.duration_minutes
        )
        lesson = LessonRecord(
            id=lesson_id,
            business_id=self.business_id,
            monthly_plan_id=plan.id,
            is_one_off=True,
            creation_fingerprint=fingerprint,
            local_date=request.local_date,
            starts_at=times.starts_at,
            ends_at=times.ends_at,
            title=request.title,
            venue_id=venue.id if venue else None,
            venue_name=venue.name if venue else None,
            participant_count=len(students),
        )
        self._snapshot_class(lesson, class_type)
        self.session.add(lesson)
        self._flush()
        ResourceAllocationLifecycle.assign_teaching_coaches(self.session, lesson, coaches)
        ResourceAllocationLifecycle.validate_estimates(self.session, self.business_id, [lesson])
        for student in students:
            participant = LessonParticipantRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                lesson_id=lesson.id,
                student_id=student.id,
                included=True,
                reply_confirmed=True,
                booking_status=BookingStatus.BOOKED.value,
            )
            self._snapshot_student(participant, lesson, student, plan.currency)
            self.session.add(participant)
        self.commit()
        return OneDateResponse(id=lesson_id, local_date=request.local_date)

    def record_reply(self, month: str, request: ReplyRequest) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        if plan.version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        lessons, participants = self._plan_rows(plan)
        lesson_ids = {
            lesson.id
            for lesson in lessons
            if lesson.recurring_slot_id == request.recurring_slot_id and lesson.source_active
        }
        records = [
            row
            for row in participants
            if row.lesson_id in lesson_ids
            and row.student_id == request.student_id
            and row.source_active
            and row.root_participant_id is None
            and row.kind == "regular"
        ]
        if not records:
            raise CatalogNotFound("This student is not enrolled in that class for this month.")
        if plan.revision is not None:
            if request.expected_lesson_ids is not None:
                raise PlanningValidationError("Edit the dates in the open revision.")
            revision = PlanRevision.read(plan)
            billed, shared = self._billed_bookings(plan)
            open_ids = {lesson.id for lesson in lessons if not revision.is_closed(lesson)}
            for row in records:
                if request.include_all is not None and row.lesson_id in open_ids:
                    self._stage_selection(revision, row, request.include_all, billed, shared)
                revision.stage_flag(
                    revision.replies, row.id, row.reply_confirmed, request.confirmed
                )
            return self._save_revision(plan, revision, lessons, participants)
        changed_ids: set[str] = set()
        if request.include_all is not None:
            self._check_editable(plan, request.version)
            open_ids = {lesson.id for lesson in lessons if not lesson.is_closed}
            for row in records:
                if row.lesson_id in open_ids and row.included != request.include_all:
                    row.included = request.include_all
                    changed_ids.add(row.lesson_id)
        if request.expected_lesson_ids is not None:
            if plan.status != PlanStatus.CONFIRMED.value or not request.confirmed:
                raise PlanningValidationError(
                    "Exact late dates must accompany a confirmed reply to a published plan."
                )
            expected = set(request.expected_lesson_ids)
            open_ids = {lesson.id for lesson in lessons if not lesson.is_closed}
            listed = [record for record in records if record.lesson_id in open_ids]
            if not expected <= {record.lesson_id for record in listed}:
                raise CatalogNotFound("Choose only this student's listed dates for this class.")
            changed = [
                record for record in listed if record.included != (record.lesson_id in expected)
            ]
            protected_ids, shared_lessons = self._billed_bookings(plan)
            if any(
                not self._late_selection_editable(row, protected_ids, shared_lessons)
                for row in changed
            ):
                raise CatalogConflict(
                    "A selected date is already confirmed, billed, moved or has attendance "
                    "history. Reload and review the booking."
                )
            for row in changed:
                row.included = row.lesson_id in expected
                changed_ids.add(row.lesson_id)
        self._advance_version(plan)
        for row in records:
            row.reply_confirmed = request.confirmed
        if changed_ids:
            self._update_counts(
                [lesson for lesson in lessons if lesson.id in changed_ids], participants
            )
            return self._finish(plan, lessons, participants, changed_ids)
        self._flush()
        response = self._response(plan, lessons, participants)
        self.commit()
        return response

    def _billed_bookings(self, plan: MonthlyPlanRecord) -> tuple[set[str], set[str]]:
        if plan.status != PlanStatus.CONFIRMED.value:
            return set(), set()
        charges = self.session.execute(
            select(ChargeRecord.participant_id, ChargeRecord.lesson_id, ChargeRecord.fee_scope)
            .join(
                LessonRecord,
                (LessonRecord.id == ChargeRecord.lesson_id)
                & (LessonRecord.business_id == ChargeRecord.business_id),
            )
            .where(
                ChargeRecord.business_id == self.business_id,
                LessonRecord.monthly_plan_id == plan.id,
            )
        )
        participants: set[str] = set()
        shared_lessons: set[str] = set()
        for participant_id, lesson_id, fee_scope in charges:
            participants.add(participant_id)
            if fee_scope == "lesson":
                shared_lessons.add(lesson_id)
        return participants, shared_lessons

    @staticmethod
    def _late_selection_editable(
        row: LessonParticipantRecord, billed: set[str], shared_lessons: set[str]
    ) -> bool:
        return not row.reply_confirmed and MonthlyPlanningService._selection_editable(
            row, billed, shared_lessons
        )

    @staticmethod
    def _selection_editable(
        row: LessonParticipantRecord, billed: set[str], shared_lessons: set[str]
    ) -> bool:
        return (
            row.source_active
            and row.kind == "regular"
            and row.root_participant_id is None
            and not row.operational_added
            and not row.advance_notice
            and not row.cancelled_before_billing
            and row.booking_status == BookingStatus.BOOKED.value
            and row.attendance_status == AttendanceStatus.UNMARKED.value
            and not row.attendance_note
            and row.id not in billed
            and not (row.fee_scope == "lesson" and row.lesson_id in shared_lessons)
        )

    @classmethod
    def _stage_selection(
        cls,
        revision: PlanRevision,
        row: LessonParticipantRecord,
        included: bool,
        billed: set[str],
        shared: set[str],
    ) -> None:
        if included != row.included and not cls._selection_editable(row, billed, shared):
            raise CatalogConflict("Change this recorded booking from the lesson roster.")
        revision.stage_flag(revision.selections, row.id, row.included, included)

    def select_dates(self, month: str, request: SelectionsRequest) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_draft_or_revision(plan, request.version)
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
        if plan.revision is not None:
            revision = PlanRevision.read(plan)
            billed, shared = self._billed_bookings(plan)
            active_ids = {lesson.id for lesson in lessons if lesson.source_active}
            for record, included in changes:
                if record.lesson_id not in active_ids and included != record.included:
                    raise CatalogConflict("This lesson is no longer active on the calendar.")
                self._stage_selection(revision, record, included, billed, shared)
            return self._save_revision(plan, revision, lessons, participants)
        self._advance_version(plan)
        for record, included in changes:
            record.included = included
        self._update_counts(lessons, participants)
        return self._finish(plan, lessons, participants)

    def close_dates(self, month: str, request: ClosuresRequest) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_draft_or_revision(plan, request.version)
        planning_month = PlanningMonth.parse(month)
        if request.start_date > request.end_date:
            raise PlanningValidationError("The closure start date must not be after its end date.")
        if not planning_month.contains(request.start_date) or not planning_month.contains(
            request.end_date
        ):
            raise PlanningValidationError("Both closure dates must be within the selected month.")
        if request.keep_assignments and (
            request.recurring_slot_id is None or request.start_date != request.end_date
        ):
            raise PlanningValidationError("Choose one class and one date to skip a single lesson.")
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
        if plan.revision is not None:
            revision = PlanRevision.read(plan)
            billed, shared = self._billed_bookings(plan)
            protected = self._protected_lessons(plan, participants, billed, shared)
            for lesson in changes:
                if request.closed != lesson.is_closed and (
                    not lesson.source_active or lesson.id in protected
                ):
                    raise CatalogConflict(
                        "Use Lesson options for a lesson with recorded bookings or expenses."
                    )
                revision.set_closure(lesson, request.closed)
            return self._save_revision(plan, revision, lessons, participants)
        self._advance_version(plan)
        if not request.keep_assignments:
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
        self._check_draft_or_revision(plan, version)
        lessons, participants = self._plan_rows(plan)
        if plan.revision is not None:
            return self._publish_revision(plan, lessons, participants)
        # Skip/Undo in the draft keeps the actual bookings. Publishing a skipped
        # date releases them; later reopening must not imply the venue still confirms.
        ResourceAllocationLifecycle.require_reconfirmation(
            self.session, self.business_id, [lesson.id for lesson in lessons if lesson.is_closed]
        )
        plan.status = PlanStatus.CONFIRMED.value
        self._advance_version(plan)
        return self._finish(plan, lessons, participants)

    def reopen(self, month: str, version: int) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_plan_version(plan, version)
        if plan.status != PlanStatus.CONFIRMED.value or plan.revision is not None:
            raise CatalogConflict("Only a confirmed plan can be re-opened.")
        lessons, participants = self._plan_rows(plan)
        return self._save_revision(plan, PlanRevision(), lessons, participants)

    def discard_revision(self, month: str, version: int) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_plan_version(plan, version)
        if plan.revision is None:
            raise CatalogConflict("There are no draft changes to discard.")
        lessons, participants = self._plan_rows(plan)
        return self._save_revision(plan, None, lessons, participants)

    def _save_revision(
        self,
        plan: MonthlyPlanRecord,
        revision: PlanRevision | None,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
    ) -> MonthlyPlanResponse:
        plan.revision = revision.model_dump() if revision is not None else None
        self._advance_version(plan)
        return self._finish(plan, lessons, participants, set())

    def record_courts(
        self, month: str, lesson_id: str, request: PlannedCourtsRequest
    ) -> MonthlyPlanResponse:
        plan = self._required_plan(month)
        self._check_draft_or_revision(plan, request.version)
        lessons, participants = self._plan_rows(plan)
        lesson = next((row for row in lessons if row.id == lesson_id), None)
        if lesson is None:
            raise CatalogNotFound("Lesson not found in this plan.")
        revision = PlanRevision.read(plan)
        if not lesson.source_active or revision.is_closed(lesson):
            raise CatalogConflict("Reopen this lesson before recording courts.")
        court_ids = request.court_ids
        if request.new_court_numbers:
            court_ids = self.resources.include_numbered_courts(
                lesson, court_ids, request.new_court_numbers
            )
        courts = MonthlyCourts(self.session, plan)
        courts.validate(lesson, court_ids)
        if plan.revision is not None:
            revision.set_courts(lesson_id, courts.confirmed.get(lesson_id, []), court_ids)
            return self._save_revision(plan, revision, lessons, participants)
        self.resources.set_confirmed(lesson, ResourceKind.COURT, court_ids)
        ResourceAllocationLifecycle.validate_estimates(self.session, self.business_id, [lesson])
        return self._finish(plan, lessons, participants, set())

    def _protected_lessons(
        self,
        plan: MonthlyPlanRecord,
        participants: list[LessonParticipantRecord],
        billed: set[str],
        shared: set[str],
    ) -> set[str]:
        protected = {
            row.lesson_id
            for row in participants
            if row.id in billed
            or (row.source_active and not self._selection_editable(row, billed, shared))
        }
        expenses = self.session.scalars(
            select(ExpenseRecord.lesson_id)
            .join(
                LessonRecord,
                (LessonRecord.id == ExpenseRecord.lesson_id)
                & (LessonRecord.business_id == ExpenseRecord.business_id),
            )
            .where(
                ExpenseRecord.business_id == self.business_id,
                LessonRecord.monthly_plan_id == plan.id,
                ExpenseRecord.is_reversed.is_(False),
            )
        )
        return protected | {lesson_id for lesson_id in expenses if lesson_id}

    def _publish_revision(
        self,
        plan: MonthlyPlanRecord,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
    ) -> MonthlyPlanResponse:
        revision = PlanRevision.read(plan)
        by_lesson = {row.id: row for row in lessons}
        by_participant = {row.id: row for row in participants}
        billed, shared = self._billed_bookings(plan)
        protected = self._protected_lessons(plan, participants, billed, shared)
        affected: set[str] = set()
        for lesson_id, closure in revision.closures.items():
            lesson = by_lesson.get(lesson_id)
            if lesson is None or not lesson.source_active or lesson_id in protected:
                raise CatalogConflict(
                    "This lesson now has recorded changes. Review it on the calendar."
                )
            if (
                lesson.resource_version != closure.resource_version
                or lesson.attendance_version != closure.attendance_version
            ):
                raise CatalogConflict(
                    "A lesson you edited changed on the calendar. Review your skip or undo it."
                )
            lesson.is_closed = closure.closed
            affected.add(lesson_id)
        ResourceAllocationLifecycle.require_reconfirmation(
            self.session, self.business_id, list(affected)
        )
        for participant_id, included in revision.selections.items():
            row = by_participant.get(participant_id)
            if (
                row is None
                or not by_lesson[row.lesson_id].source_active
                or not self._selection_editable(row, billed, shared)
            ):
                raise CatalogConflict(
                    "A changed booking has history. Review the booking on its roster."
                )
            row.included = included
            affected.add(row.lesson_id)
        for participant_id, replied in revision.replies.items():
            row = by_participant.get(participant_id)
            if row is None or not row.source_active or not by_lesson[row.lesson_id].source_active:
                raise CatalogConflict("The lesson for a changed reply is no longer active.")
            row.reply_confirmed = replied
        if revision.courts:
            courts = MonthlyCourts(self.session, plan)
            for lesson_id, edit in revision.courts.items():
                lesson = by_lesson.get(lesson_id)
                if lesson is None or not lesson.source_active:
                    raise CatalogConflict("A lesson with changed courts is no longer active.")
                if lesson.is_closed:
                    continue
                current = set(courts.confirmed.get(lesson_id, []))
                if current != set(edit.original_ids) and current != set(edit.selected_ids):
                    raise CatalogConflict(
                        "Court bookings changed on the calendar. Review your court selection."
                    )
                courts.validate(lesson, edit.selected_ids)
                self.resources.set_confirmed(lesson, ResourceKind.COURT, edit.selected_ids)
                ResourceAllocationLifecycle.validate_estimates(
                    self.session, self.business_id, [lesson]
                )
        self._update_counts([row for row in lessons if row.id in affected], participants)
        plan.revision = None
        self._advance_version(plan)
        return self._finish(plan, lessons, participants, affected)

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
        if plan is None or not plan.draft_prepared:
            raise CatalogNotFound("Monthly plan not found.")
        return plan

    @staticmethod
    def _check_plan_version(plan: MonthlyPlanRecord, version: int) -> None:
        if plan.version != version:
            raise StaleCatalogVersion(STALE_RECORD)

    @classmethod
    def _check_editable(cls, plan: MonthlyPlanRecord, version: int) -> None:
        cls._check_plan_version(plan, version)
        if plan.status != PlanStatus.DRAFT.value:
            raise CatalogConflict("This monthly plan is confirmed and cannot be edited.")

    @classmethod
    def _check_draft_or_revision(cls, plan: MonthlyPlanRecord, version: int) -> None:
        if plan.revision is None:
            cls._check_editable(plan, version)
        else:
            cls._check_plan_version(plan, version)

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
                    LessonRecord.is_one_off.is_(False),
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
                    LessonRecord.is_one_off.is_(False),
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
        coaches_by_slot: dict[str, list[CoachRecord]] = {}
        for slot_id, coach in self.session.execute(
            select(RecurringSlotCoachRecord.recurring_slot_id, CoachRecord)
            .join(CoachRecord)
            .where(
                RecurringSlotCoachRecord.business_id == self.business_id,
                CoachRecord.is_active.is_(True),
            )
        ):
            coaches_by_slot.setdefault(slot_id, []).append(coach)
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
                        coaches=tuple(coaches_by_slot.get(slot.id, [])),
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
            if lesson.id not in resource_context:
                ResourceAllocationLifecycle.assign_teaching_coaches(
                    self.session, lesson, occurrence.coaches
                )
            for student in occurrence.students:
                participant = existing_participants.get((lesson.id, student.id))
                if participant is None:
                    participant = LessonParticipantRecord(
                        id=str(uuid4()),
                        business_id=self.business_id,
                        lesson_id=lesson.id,
                        student_id=student.id,
                        included=True,
                        reply_confirmed=False,
                        booking_status=BookingStatus.BOOKED.value,
                    )
                    self.session.add(participant)
                    participants.append(participant)
                self._snapshot_student(participant, lesson, student, plan.currency)

    @staticmethod
    def _snapshot_student(
        participant: LessonParticipantRecord,
        lesson: LessonRecord,
        student: StudentRecord,
        currency: str,
    ) -> None:
        participant.student_name = student.name
        participant.billing_frequency = student.billing_frequency
        participant.source_active = True
        participant.fee_amount_minor = lesson.fee_amount_minor
        participant.fee_unit = lesson.fee_unit or "lesson"
        participant.fee_scope = lesson.fee_scope or "student"
        participant.fee_currency = currency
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
        MonthlyPlanningService._snapshot_class(lesson, occurrence.class_type)
        lesson.source_active = True

    @staticmethod
    def _snapshot_class(lesson: LessonRecord, class_type: ClassTypeRecord) -> None:
        lesson.class_type_name = class_type.name
        lesson.fee_amount_minor = class_type.fee_amount_minor
        lesson.fee_unit = class_type.fee_unit
        lesson.fee_scope = class_type.fee_scope
        lesson.players_per_court = class_type.players_per_court
        lesson.players_per_coach = class_type.players_per_coach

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
                and not participant.advance_notice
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
        changed_ids: set[str] | None = None,
    ) -> MonthlyPlanResponse:
        affected_lessons = [
            lesson for lesson in lessons if changed_ids is None or lesson.id in changed_ids
        ]
        for lesson in affected_lessons:
            lesson.resource_version += 1
            lesson.attendance_version += 1
        ResourceAllocationLifecycle.validate_estimates(
            self.session, self.business_id, affected_lessons
        )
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

    def _response(
        self,
        plan: MonthlyPlanRecord,
        lessons: list[LessonRecord],
        participants: list[LessonParticipantRecord],
    ) -> MonthlyPlanResponse:
        by_lesson: dict[str, list[LessonParticipantRecord]] = {}
        billed, shared_lessons = self._billed_bookings(plan)
        revising = plan.revision is not None
        revision = PlanRevision.read(plan)
        courts = MonthlyCourts(self.session, plan)
        protected_lessons = (
            self._protected_lessons(plan, participants, billed, shared_lessons)
            if revising
            else set()
        )
        for participant in participants:
            by_lesson.setdefault(participant.lesson_id, []).append(participant)
        lesson_responses: list[MonthlyLessonResponse] = []
        for lesson in sorted(lessons, key=lambda item: (item.starts_at, item.id)):
            closed = revision.is_closed(lesson)
            lesson_open = lesson.source_active and not closed
            participant_responses = [
                ParticipantResponse(
                    id=record.id,
                    student_id=record.student_id,
                    student_name=record.student_name,
                    billing_frequency=BillingFrequency(record.billing_frequency),
                    source_active=record.source_active,
                    included=revision.selections.get(record.id, record.included),
                    reply_confirmed=revision.replies.get(record.id, record.reply_confirmed),
                    selection_editable=lesson.source_active
                    and (
                        plan.status == PlanStatus.DRAFT.value
                        or (revising and self._selection_editable(record, billed, shared_lessons))
                    ),
                    late_selection_editable=plan.status == PlanStatus.CONFIRMED.value
                    and lesson_open
                    and self._late_selection_editable(record, billed, shared_lessons),
                    is_regular_enrolment=record.kind == "regular"
                    and record.root_participant_id is None,
                    effective_included=(
                        lesson_open
                        and record.source_active
                        and (
                            revision.selections.get(record.id, record.included)
                            or record.operational_added
                        )
                        and record.booking_status == BookingStatus.BOOKED.value
                        and not record.advance_notice
                    ),
                )
                for record in sorted(
                    by_lesson.get(lesson.id, []),
                    key=lambda item: (item.student_name.casefold(), item.id),
                )
            ]
            court_edit = revision.courts.get(lesson.id)
            lesson_responses.append(
                MonthlyLessonResponse.model_validate(lesson).model_copy(
                    update={
                        "participants": participant_responses,
                        "is_closed": closed,
                        "closure_editable": lesson.source_active
                        and (
                            plan.status == PlanStatus.DRAFT.value
                            or (revising and lesson.id not in protected_lessons)
                        ),
                        "participant_count": sum(
                            row.effective_included for row in participant_responses
                        ),
                        "court_ids": court_edit.selected_ids
                        if court_edit
                        else courts.confirmed.get(lesson.id, []),
                        "court_choices": courts.choices(
                            lesson, court_edit.selected_ids if court_edit else None
                        ),
                    }
                )
            )
        return MonthlyPlanResponse.model_validate(plan).model_copy(
            update={
                "lessons": lesson_responses,
                "is_revision": revising,
                "status": PlanStatus.DRAFT if revising else PlanStatus(plan.status),
                "carried_lessons": ReconciliationLedger(
                    self.session, self.business_id
                ).available_before(plan.month),
            }
        )
