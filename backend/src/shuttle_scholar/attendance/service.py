from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

from sqlalchemy import or_, select

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus, ParticipationKind
from shuttle_scholar.attendance.schemas import (
    AddParticipantRequest,
    AttendanceHistory,
    AttendanceParticipant,
    AttendanceRequest,
    AttendanceResponse,
    CalendarMarksRequest,
    MoveOption,
    MoveRequest,
    MoveResponse,
)
from shuttle_scholar.lesson_resources.schemas import LessonSummary
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import (
    BillingFrequency,
    CatalogConflict,
    CatalogNotFound,
    FeeScope,
    RateUnit,
    StaleCatalogVersion,
)
from shuttle_scholar.persistence.models import (
    ChargeRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    ParticipantMoveRecord,
    ParticipantTypeAssignmentRecord,
    ParticipationTypeRecord,
    StudentRecord,
)
from shuttle_scholar.planning.domain import LessonClock, PlanningMonth, PlanStatus
from shuttle_scholar.reconciliation.domain import EntitlementStatus


class AttendanceService(OwnerCatalogAccess):
    def list_lessons(self, month: str) -> list[LessonSummary]:
        planning_month = PlanningMonth.parse(month)
        rows = self.session.execute(
            select(LessonRecord, MonthlyPlanRecord)
            .join(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonRecord.business_id == self.business_id,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
                or_(
                    MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value, LessonRecord.is_one_off
                ),
            )
            .order_by(LessonRecord.starts_at, LessonRecord.id)
        )
        return [
            self._summary(lesson, plan)
            for lesson, plan in rows
            if planning_month.contains(
                lesson.starts_at.astimezone(LessonClock(plan.business_timezone).timezone).date()
            )
        ]

    def read(self, lesson_id: str) -> AttendanceResponse:
        return self._response(self._lesson(lesson_id))

    def add(self, lesson_id: str, request: AddParticipantRequest) -> AttendanceResponse:
        lesson = self._lesson(lesson_id)
        self._check_version(lesson, request.version)
        participation_type = self.reference(
            ParticipationTypeRecord, request.participation_type_id or request.kind.value
        )
        if participation_type.kind != request.kind.value:
            raise CatalogConflict("The participation type does not match the selected fee rule.")
        if (
            request.fee_amount_minor is None
            and lesson.fee_scope == FeeScope.LESSON.value
            and self.session.scalar(
                select(ChargeRecord).where(
                    ChargeRecord.business_id == self.business_id,
                    ChargeRecord.lesson_id == lesson.id,
                    ChargeRecord.fee_scope == FeeScope.LESSON.value,
                )
            )
            is not None
        ):
            raise CatalogConflict(
                "This lesson's shared fees are already generated. Enter an explicit booking fee."
            )
        student = self.reference(StudentRecord, request.student_id)
        participant = self._student_booking(lesson, student.id)
        if participant is None:
            participant = LessonParticipantRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                lesson_id=lesson.id,
                student_id=student.id,
                included=True,
                source_active=True,
            )
            self.session.add(participant)
        elif not self._unused_exclusion(participant):
            raise CatalogConflict("This student already has a booking or attendance history here.")
        explicit_fee = request.fee_amount_minor is not None
        participant.student_name = student.name
        participant.billing_frequency = (
            request.billing_frequency.value
            if request.billing_frequency is not None
            else student.billing_frequency
        )
        participant.kind = request.kind.value
        participant.reply_confirmed = True
        participant.operational_added = True
        participant.fee_amount_minor = (
            request.fee_amount_minor if explicit_fee else lesson.fee_amount_minor
        )
        participant.fee_unit = (
            RateUnit.LESSON.value if explicit_fee else (lesson.fee_unit or "lesson")
        )
        participant.fee_scope = (
            FeeScope.STUDENT.value if explicit_fee else (lesson.fee_scope or "student")
        )
        participant.fee_currency = self._plan(lesson).currency
        participant.fee_duration_minutes = int(
            (lesson.ends_at - lesson.starts_at).total_seconds() // 60
        )
        self._assign_type(participant, participation_type.id)
        self._finish([lesson])
        response = self._response(lesson)
        self.commit()
        return response

    def mark(self, participant_id: str, request: AttendanceRequest) -> AttendanceResponse:
        participant = self._participant(participant_id)
        lesson = self._lesson(participant.lesson_id)
        self._check_version(lesson, request.version)
        self.check_reconciliation(participant)
        if participant.booking_status == BookingStatus.MOVED.value:
            if request.attendance_status == AttendanceStatus.PRESENT:
                raise CatalogConflict("A moved booking cannot be marked present at its old lesson.")
        elif not self._effective(participant):
            raise CatalogConflict("Excluded bookings cannot be marked absent or present.")
        participant.attendance_status = request.attendance_status.value
        participant.attendance_note = request.attendance_note
        self._finish([lesson])
        response = self._response(lesson)
        self.commit()
        return response

    def calendar_marks(self, lesson_id: str, request: CalendarMarksRequest) -> AttendanceResponse:
        lesson = self._lesson(lesson_id)
        self._check_version(lesson, request.version)
        participants = {row.id: row for row in self._participants(lesson)}
        updates = {mark.participant_id: mark.status.value for mark in request.marks}
        if len(updates) != len(request.marks):
            raise CatalogConflict("Choose only one attendance mark per student.")
        for participant_id in updates:
            participant = participants.get(participant_id)
            if participant is None or not self._effective(participant):
                raise CatalogConflict("This student is not expected at the selected lesson.")
            self.check_reconciliation(participant)
        for participant_id, status in updates.items():
            participants[participant_id].attendance_status = status
        self._finish([lesson])
        response = self._response(lesson)
        self.commit()
        return response

    def move_options(self, participant_id: str, month: str | None = None) -> list[MoveOption]:
        source = self._participant(participant_id)
        lesson = self._lesson(source.lesson_id)
        zone = LessonClock(self._plan(lesson).business_timezone).timezone
        day = lesson.starts_at.astimezone(zone).date()
        monday = day - timedelta(days=day.weekday())
        beginning = datetime.combine(monday, time.min, zone)
        end = (
            beginning + timedelta(days=7)
            if (date.max - monday).days >= 7
            else datetime.max.replace(tzinfo=UTC)
        )
        if month is None:
            period = (LessonRecord.starts_at >= beginning, LessonRecord.starts_at < end)
        else:
            if (
                source.attendance_status != AttendanceStatus.UNMARKED.value
                or day < datetime.now(zone).date()
            ):
                raise CatalogConflict("Choose an upcoming unmarked booking for this move.")
            target_month = PlanningMonth.parse(month)
            period = (
                LessonRecord.local_date >= date(target_month.year, target_month.month, 1),
                LessonRecord.local_date <= target_month.last_date(),
            )
        rows = self.session.execute(
            select(LessonRecord, MonthlyPlanRecord)
            .join(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonRecord.business_id == self.business_id,
                LessonRecord.starts_at >= datetime.now(UTC),
                *period,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
                or_(
                    MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value, LessonRecord.is_one_off
                ),
                LessonRecord.id != lesson.id,
            )
            .order_by(LessonRecord.starts_at, LessonRecord.id)
        ).all()
        if not rows:
            return []
        # A Sunday replacement can still overlap an existing booking on Monday.
        first_start = min(target.starts_at for target, _plan in rows)
        last_end = max(target.ends_at for target, _plan in rows)
        bookings = self.session.execute(
            select(LessonParticipantRecord, LessonRecord)
            .join(
                LessonRecord,
                (LessonRecord.id == LessonParticipantRecord.lesson_id)
                & (LessonRecord.business_id == LessonParticipantRecord.business_id),
            )
            .join(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonParticipantRecord.business_id == self.business_id,
                LessonParticipantRecord.student_id == source.student_id,
                LessonRecord.id != lesson.id,
                LessonRecord.ends_at > first_start,
                LessonRecord.starts_at < last_end,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
                or_(
                    MonthlyPlanRecord.status == PlanStatus.CONFIRMED.value, LessonRecord.is_one_off
                ),
            )
        ).all()
        existing = {other.id: booking for booking, other in bookings}
        occupied = [other for booking, other in bookings if self._effective(booking)]
        return [
            MoveOption(lesson=self._summary(target, plan), version=target.attendance_version)
            for target, plan in rows
            if (target.id not in existing or self._unused_exclusion(existing[target.id]))
            and not any(
                other.starts_at < target.ends_at and target.starts_at < other.ends_at
                for other in occupied
            )
        ]

    def move(
        self,
        participant_id: str,
        request: MoveRequest,
        *,
        commit: bool = True,
        makeup_source: LessonRecord | None = None,
    ) -> MoveResponse:
        source = self._participant(participant_id)
        source_lesson = (
            makeup_source if makeup_source is not None else self._lesson(source.lesson_id)
        )
        self._check_version(source_lesson, request.version)
        self.check_reconciliation(source)
        if not self._effective(source):
            raise CatalogConflict("Only an included booking that has not moved can be rescheduled.")
        if source.attendance_status == AttendanceStatus.PRESENT.value:
            raise CatalogConflict("Correct attendance before moving a booking marked present.")
        if request.target_lesson_id == source_lesson.id:
            raise CatalogConflict("Choose a different lesson for the move.")
        target_lesson = self._lesson(request.target_lesson_id)
        self._check_version(target_lesson, request.target_version)
        if (request.same_week or request.target_month is not None) and not any(
            option.lesson.id == target_lesson.id
            for option in self.move_options(
                source.id, None if request.same_week else request.target_month
            )
        ):
            raise CatalogConflict("Choose an available replacement without a booking conflict.")
        target = self._student_booking(target_lesson, source.student_id)
        if target is None:
            target = LessonParticipantRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                lesson_id=target_lesson.id,
                student_id=source.student_id,
                source_active=True,
                included=True,
            )
            self.session.add(target)
        elif not self._unused_exclusion(target):
            raise CatalogConflict(
                "This student already has a booking or attendance history at the destination."
            )
        root_id = source.root_participant_id or source.id
        target.student_name = source.student_name
        target.reply_confirmed = source.reply_confirmed
        target.billing_frequency = source.billing_frequency
        target.kind = source.kind
        target.operational_added = True
        target.root_participant_id = root_id
        target.fee_amount_minor = source.fee_amount_minor
        target.fee_unit = source.fee_unit
        target.fee_scope = source.fee_scope
        target.fee_currency = source.fee_currency
        target.fee_duration_minutes = source.fee_duration_minutes
        source_type = self.session.get(
            ParticipantTypeAssignmentRecord, (source.id, self.business_id)
        )
        self._assign_type(
            target, source_type.participation_type_id if source_type is not None else source.kind
        )
        source.booking_status = BookingStatus.MOVED.value
        self.session.flush()
        self.session.add(
            ParticipantMoveRecord(
                source_participant_id=source.id,
                target_participant_id=target.id,
                root_participant_id=root_id,
                business_id=self.business_id,
            )
        )
        self._finish([source_lesson, target_lesson])
        response = MoveResponse(
            source=self._response(source_lesson), target=self._response(target_lesson)
        )
        if commit:
            self.commit()
        return response

    def _assign_type(self, participant: LessonParticipantRecord, type_id: str) -> None:
        self.session.flush()
        assignment = self.session.get(
            ParticipantTypeAssignmentRecord, (participant.id, self.business_id)
        )
        if assignment is None:
            self.session.add(
                ParticipantTypeAssignmentRecord(
                    participant_id=participant.id,
                    business_id=self.business_id,
                    participation_type_id=type_id,
                )
            )
        else:
            assignment.participation_type_id = type_id

    def check_reconciliation(self, participant: LessonParticipantRecord) -> None:
        root_id = participant.root_participant_id or participant.id
        entitlement = self.session.scalar(
            select(LessonEntitlementRecord)
            .join(
                ChargeRecord,
                (ChargeRecord.id == LessonEntitlementRecord.charge_id)
                & (ChargeRecord.business_id == LessonEntitlementRecord.business_id),
            )
            .where(
                LessonEntitlementRecord.business_id == self.business_id,
                ChargeRecord.participant_id == root_id,
                LessonEntitlementRecord.status.in_(
                    [
                        EntitlementStatus.AVAILABLE.value,
                        EntitlementStatus.CREDIT_APPLIED.value,
                        EntitlementStatus.CANCELLED_UNPAID.value,
                    ]
                ),
            )
        )
        if entitlement is not None:
            raise CatalogConflict(
                "Reverse the missed-lesson decision before changing this booking."
            )

    def _participant(self, participant_id: str) -> LessonParticipantRecord:
        row = self.session.get(LessonParticipantRecord, (participant_id, self.business_id))
        if row is None:
            raise CatalogNotFound("Participant not found.")
        return row

    def _lesson(self, lesson_id: str) -> LessonRecord:
        lesson = self.session.get(LessonRecord, (lesson_id, self.business_id))
        if lesson is None:
            raise CatalogNotFound("Lesson not found.")
        if not lesson.source_active or lesson.is_closed:
            raise CatalogConflict("Choose an active lesson that is not closed.")
        if not lesson.is_one_off and self._plan(lesson).status != PlanStatus.CONFIRMED.value:
            raise CatalogConflict("Confirm the monthly plan before recording attendance or moves.")
        return lesson

    def _plan(self, lesson: LessonRecord) -> MonthlyPlanRecord:
        if lesson.monthly_plan_id is None:
            raise CatalogConflict("This lesson has no planned student roster.")
        plan = self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
        if plan is None:
            raise CatalogNotFound("Monthly plan not found.")
        return plan

    def _participants(self, lesson: LessonRecord) -> list[LessonParticipantRecord]:
        return list(
            self.session.scalars(
                select(LessonParticipantRecord)
                .where(
                    LessonParticipantRecord.business_id == self.business_id,
                    LessonParticipantRecord.lesson_id == lesson.id,
                )
                .order_by(LessonParticipantRecord.student_name, LessonParticipantRecord.id)
            )
        )

    def _student_booking(
        self, lesson: LessonRecord, student_id: str
    ) -> LessonParticipantRecord | None:
        return self.session.scalar(
            select(LessonParticipantRecord).where(
                LessonParticipantRecord.business_id == self.business_id,
                LessonParticipantRecord.lesson_id == lesson.id,
                LessonParticipantRecord.student_id == student_id,
            )
        )

    def _unused_exclusion(self, participant: LessonParticipantRecord) -> bool:
        if (
            participant.included
            or not participant.source_active
            or participant.operational_added
            or participant.advance_notice
            or participant.booking_status != BookingStatus.BOOKED.value
            or participant.attendance_status != AttendanceStatus.UNMARKED.value
            or participant.attendance_note
            or participant.root_participant_id is not None
        ):
            return False
        return (
            self.session.scalar(
                select(ParticipantMoveRecord).where(
                    ParticipantMoveRecord.business_id == self.business_id,
                    or_(
                        ParticipantMoveRecord.source_participant_id == participant.id,
                        ParticipantMoveRecord.target_participant_id == participant.id,
                    ),
                )
            )
            is None
        )

    @staticmethod
    def _check_version(lesson: LessonRecord, version: int) -> None:
        if lesson.attendance_version != version:
            raise StaleCatalogVersion(STALE_RECORD)

    @staticmethod
    def _effective(participant: LessonParticipantRecord) -> bool:
        return (
            participant.source_active
            and not participant.advance_notice
            and (participant.included or participant.operational_added)
            and participant.booking_status == BookingStatus.BOOKED.value
        )

    def _finish(self, lessons: list[LessonRecord]) -> None:
        plans: dict[str, MonthlyPlanRecord] = {}
        for lesson in lessons:
            lesson.participant_count = (
                sum(self._effective(row) for row in self._participants(lesson))
                if lesson.source_active and not lesson.is_closed
                else 0
            )
            lesson.attendance_version += 1
            lesson.resource_version += 1
            plan = self._plan(lesson)
            plans[plan.id] = plan
        for plan in plans.values():
            plan.version += 1
            plan.updated_at = datetime.now(UTC)
        self.session.flush()

    @staticmethod
    def _summary(lesson: LessonRecord, plan: MonthlyPlanRecord) -> LessonSummary:
        return LessonSummary(
            id=lesson.id,
            title=lesson.title,
            starts_at=lesson.starts_at,
            ends_at=lesson.ends_at,
            venue_id=lesson.venue_id,
            venue_name=lesson.venue_name,
            participant_count=lesson.participant_count,
            plan_status=PlanStatus.CONFIRMED if lesson.is_one_off else PlanStatus(plan.status),
            currency=plan.currency,
            business_timezone=plan.business_timezone,
        )

    def _response(self, lesson: LessonRecord) -> AttendanceResponse:
        participants = self._participants(lesson)
        notices = [row.id for row in participants if row.advance_notice]
        carryovers = (
            set(
                self.session.scalars(
                    select(LessonEntitlementRecord.participant_id).where(
                        LessonEntitlementRecord.business_id == self.business_id,
                        LessonEntitlementRecord.participant_id.in_(notices),
                        LessonEntitlementRecord.status.in_(
                            [
                                EntitlementStatus.AVAILABLE.value,
                                EntitlementStatus.CREDIT_APPLIED.value,
                            ]
                        ),
                    )
                )
            )
            if notices
            else set()
        )
        roots = {row.root_participant_id or row.id for row in participants}
        history_rows = list(
            self.session.execute(
                select(LessonParticipantRecord, LessonRecord)
                .join(
                    LessonRecord,
                    (LessonRecord.id == LessonParticipantRecord.lesson_id)
                    & (LessonRecord.business_id == LessonParticipantRecord.business_id),
                )
                .where(
                    LessonParticipantRecord.business_id == self.business_id,
                    or_(
                        LessonParticipantRecord.id.in_(roots),
                        LessonParticipantRecord.root_participant_id.in_(roots),
                    ),
                )
                .order_by(LessonRecord.starts_at, LessonParticipantRecord.id)
            )
        )
        moves = list(
            self.session.scalars(
                select(ParticipantMoveRecord).where(
                    ParticipantMoveRecord.business_id == self.business_id,
                    ParticipantMoveRecord.root_participant_id.in_(roots),
                )
            )
        )
        incoming = {row.target_participant_id: row.source_participant_id for row in moves}
        outgoing = {row.source_participant_id: row.target_participant_id for row in moves}
        lesson_ids = {row.id: saved_lesson.id for row, saved_lesson in history_rows}
        participation_types = {
            row.id: row
            for row in self.session.scalars(
                select(ParticipationTypeRecord).where(
                    ParticipationTypeRecord.business_id == self.business_id
                )
            )
        }
        assigned_types = {
            row.participant_id: row.participation_type_id
            for row in self.session.scalars(
                select(ParticipantTypeAssignmentRecord).where(
                    ParticipantTypeAssignmentRecord.business_id == self.business_id,
                    ParticipantTypeAssignmentRecord.participant_id.in_(lesson_ids),
                )
            )
        }
        return AttendanceResponse(
            lesson=self._summary(lesson, self._plan(lesson)),
            version=lesson.attendance_version,
            participants=[
                AttendanceParticipant(
                    id=row.id,
                    student_id=row.student_id,
                    student_name=row.student_name,
                    billing_frequency=BillingFrequency(row.billing_frequency),
                    kind=ParticipationKind(row.kind),
                    participation_type_id=assigned_types.get(row.id, row.kind),
                    participation_type_name=participation_types[
                        assigned_types.get(row.id, row.kind)
                    ].name,
                    attendance_status=AttendanceStatus(row.attendance_status),
                    attendance_note=row.attendance_note,
                    booking_status=BookingStatus(row.booking_status),
                    included=row.included,
                    source_active=row.source_active,
                    operational_added=row.operational_added,
                    advance_notice=row.advance_notice,
                    paid_rollover=row.id in carryovers,
                    effective_included=self._effective(row),
                    fee_amount_minor=row.fee_amount_minor,
                    fee_unit=RateUnit(row.fee_unit),
                    fee_scope=FeeScope(row.fee_scope),
                    fee_currency=row.fee_currency,
                    fee_duration_minutes=row.fee_duration_minutes,
                    root_participant_id=row.root_participant_id or row.id,
                    previous_participant_id=incoming.get(row.id),
                    moved_to_participant_id=outgoing.get(row.id),
                    moved_to_lesson_id=lesson_ids.get(outgoing.get(row.id, "")),
                )
                for row in participants
            ],
            history=[
                AttendanceHistory(
                    participant_id=row.id,
                    lesson_id=saved_lesson.id,
                    lesson_title=saved_lesson.title,
                    starts_at=saved_lesson.starts_at,
                    student_name=row.student_name,
                    kind=ParticipationKind(row.kind),
                    participation_type_id=assigned_types.get(row.id, row.kind),
                    participation_type_name=participation_types[
                        assigned_types.get(row.id, row.kind)
                    ].name,
                    booking_status=BookingStatus(row.booking_status),
                    attendance_status=AttendanceStatus(row.attendance_status),
                    root_participant_id=row.root_participant_id or row.id,
                    previous_participant_id=incoming.get(row.id),
                )
                for row, saved_lesson in history_rows
            ],
        )
