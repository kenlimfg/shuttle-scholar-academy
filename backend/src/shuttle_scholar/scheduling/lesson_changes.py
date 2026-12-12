"""Preview and apply a whole-class change without rewriting the original bookings."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from hashlib import sha256
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from shuttle_scholar.attendance.domain import AttendanceStatus, BookingStatus
from shuttle_scholar.attendance.schemas import MoveRequest
from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, StaleCatalogVersion
from shuttle_scholar.management.schemas import ReferenceId
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    LessonChangeRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
)
from shuttle_scholar.planning.domain import LessonClock, LessonTimes, PlanStatus
from shuttle_scholar.reconciliation.domain import EntitlementStatus
from shuttle_scholar.reconciliation.schemas import ApprovalRequest
from shuttle_scholar.reconciliation.service import ReconciliationService


class LessonChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_date: date | None
    excluded_participant_ids: list[ReferenceId] = Field(default_factory=list)


class ApplyLessonChange(LessonChangeRequest):
    token: str = Field(min_length=64, max_length=64)


class StudentChange(BaseModel):
    participant_id: str
    student_name: str
    outcome: str


class LessonChangePreview(BaseModel):
    token: str
    students: list[StudentChange]
    blockers: list[str]


class LessonChangeResult(BaseModel):
    lesson_id: str | None
    local_date: date


class Outcome(StrEnum):
    MOVE = "Moves to the new date; no second charge."
    CARRY = "One fully paid lesson carries over."
    WAIVE = "Unpaid lesson charge will be waived."
    CANCEL = "Place cancelled; no new charge or credit."
    KEEP = "Existing arrangement stays unchanged."
    REVIEW = "Review this booking before changing the lesson."


@dataclass
class PreparedChange:
    source: LessonRecord
    plan: MonthlyPlanRecord
    times: LessonTimes | None
    target_plan: MonthlyPlanRecord | None
    rows: list[tuple[LessonParticipantRecord, Outcome]]
    preview: LessonChangePreview


class LessonChanges(OwnerCatalogAccess):
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        super().__init__(session, identity)
        self.actor_id = identity.user.id
        self.reconciliation = ReconciliationService(session, identity)

    def preview(self, lesson_id: str, request: LessonChangeRequest) -> LessonChangePreview:
        return self._prepare(lesson_id, request).preview

    def apply(self, lesson_id: str, request: ApplyLessonChange) -> LessonChangeResult:
        fingerprint = sha256(request.model_dump_json().encode()).hexdigest()
        saved = self.session.get(LessonChangeRecord, (lesson_id, self.business_id))
        if saved is not None:
            if saved.request_hash != fingerprint:
                raise CatalogConflict(
                    "This lesson has already been changed. Return to the calendar."
                )
            return LessonChangeResult(lesson_id=saved.replacement_id, local_date=saved.local_date)

        change = self._prepare(lesson_id, request)
        if change.preview.token != request.token:
            raise StaleCatalogVersion("The lesson or a payment changed. Review the change again.")
        if change.preview.blockers:
            raise CatalogConflict(" ".join(change.preview.blockers))
        target = self._replacement(change, request.new_date) if request.new_date else None
        source = change.source
        for row, outcome in change.rows:
            if outcome == Outcome.MOVE and target is not None:
                self.reconciliation.attendance.move(
                    row.id,
                    MoveRequest(
                        version=source.attendance_version,
                        target_lesson_id=target.id,
                        target_version=target.attendance_version,
                    ),
                    commit=False,
                )
            elif outcome in (Outcome.CARRY, Outcome.WAIVE):
                payment = self.reconciliation.original_payment(row)
                assert payment is not None
                self.reconciliation.approve(
                    row.id,
                    ApprovalRequest(
                        version=source.attendance_version,
                        bill_version=payment[0].version,
                        note="Whole-class change",
                    ),
                    cancelled_class=True,
                )
            elif outcome == Outcome.CANCEL:
                # A booking moved here may still be billable from an earlier month's root.
                root = self.session.get(
                    LessonParticipantRecord, (row.root_participant_id or row.id, self.business_id)
                )
                assert root is not None
                root.cancelled_before_billing = True
        source.is_closed = True
        source.source_active = False
        source.participant_count = 0
        source.attendance_version += 1
        source.resource_version += 1
        change.plan.version += 1
        change.plan.updated_at = datetime.now(UTC)
        assert source.local_date is not None
        result = LessonChangeResult(
            lesson_id=target.id if target else None,
            local_date=request.new_date or source.local_date,
        )
        self.session.add(
            LessonChangeRecord(
                business_id=self.business_id,
                lesson_id=source.id,
                replacement_id=result.lesson_id,
                local_date=result.local_date,
                actor_id=self.actor_id,
                request_hash=fingerprint,
                outcomes=[row.model_dump() for row in change.preview.students],
            )
        )
        self.commit()
        return result

    def _prepare(self, lesson_id: str, request: LessonChangeRequest) -> PreparedChange:
        source = self.session.get(LessonRecord, (lesson_id, self.business_id))
        if source is None:
            raise CatalogNotFound("Lesson not found.")
        plan = (
            self.session.get(MonthlyPlanRecord, (source.monthly_plan_id, self.business_id))
            if source.monthly_plan_id
            else None
        )
        if (
            not plan
            or not source.source_active
            or source.is_closed
            or (not source.is_one_off and plan.status != PlanStatus.CONFIRMED)
        ):
            raise CatalogConflict("Choose an open, published lesson.")
        clock = LessonClock(plan.business_timezone)
        today = datetime.now(UTC).astimezone(clock.timezone).date()
        if source.local_date is None or source.local_date < today:
            raise CatalogConflict("Past lessons cannot be changed here.")
        blockers: list[str] = []
        target_plan = None
        times = None
        if request.new_date:
            if request.new_date == source.local_date or request.new_date < today:
                raise CatalogConflict("Choose a different date that is not in the past.")
            month = request.new_date.isoformat()[:7]
            target_plan = self.session.scalar(
                select(MonthlyPlanRecord).where(
                    MonthlyPlanRecord.business_id == self.business_id,
                    MonthlyPlanRecord.month == month,
                )
            )
            business = self.session.get(BusinessRecord, self.business_id)
            assert business is not None
            target_clock = LessonClock(
                target_plan.business_timezone if target_plan else business.timezone
            )
            if (target_plan.currency if target_plan else business.currency) != plan.currency:
                blockers.append("The destination month uses a different currency.")
            start = source.starts_at.astimezone(clock.timezone).strftime("%H:%M")
            duration = int((source.ends_at - source.starts_at).total_seconds() // 60)
            times = target_clock.lesson_times(request.new_date, start, duration)
        roster = self.session.scalars(
            select(LessonParticipantRecord)
            .where(
                LessonParticipantRecord.business_id == self.business_id,
                LessonParticipantRecord.lesson_id == source.id,
                LessonParticipantRecord.source_active.is_(True),
                or_(
                    LessonParticipantRecord.included.is_(True),
                    LessonParticipantRecord.operational_added.is_(True),
                ),
            )
            .order_by(LessonParticipantRecord.student_name, LessonParticipantRecord.id)
        ).all()
        expected = {
            row.id
            for row in roster
            if not row.advance_notice and row.booking_status == BookingStatus.BOOKED
        }
        exceptions = set(request.excluded_participant_ids)
        if exceptions - expected or (exceptions and not times):
            raise CatalogConflict(
                "Choose exceptions only from this lesson’s expected students when moving it."
            )
        if times and expected and not expected - exceptions:
            blockers.append("No students would move. Cancel the lesson or choose another date.")
        versions = [
            str(source.attendance_version),
            str(source.resource_version),
            str(times),
            str(source.starts_at),
        ]
        rows: list[tuple[LessonParticipantRecord, Outcome]] = []
        for row in roster:
            moving = times is not None and row.id in expected and row.id not in exceptions
            outcome = self._outcome(row, moving, blockers, versions)
            rows.append((row, outcome))
        if times:
            self._check_overlaps(
                source,
                times,
                {row.student_id for row, act in rows if act == Outcome.MOVE},
                blockers,
            )
        students = [
            StudentChange(
                participant_id=row.id, student_name=row.student_name, outcome=outcome.value
            )
            for row, outcome in rows
        ]
        preview = LessonChangePreview(students=students, blockers=blockers, token="")
        intent = request.model_dump_json(exclude={"token"})
        preview.token = sha256(
            (source.id + intent + repr(versions) + preview.model_dump_json()).encode()
        ).hexdigest()
        return PreparedChange(source, plan, times, target_plan, rows, preview)

    def _outcome(
        self, row: LessonParticipantRecord, moving: bool, blockers: list[str], versions: list[str]
    ) -> Outcome:
        moved_away = row.booking_status == BookingStatus.MOVED
        payment = self.reconciliation.original_payment(row)
        if (
            (moving or moved_away)
            and payment is None
            and not row.reply_confirmed
            and not row.operational_added
            and row.root_participant_id is None
            and not row.cancelled_before_billing
        ):
            # A moved booking stays billable at its root, which must still accept a late reply.
            blockers.append(
                f"Confirm {row.student_name}’s reply in Monthly Planning "
                "before closing the original date for this move."
            )
            return Outcome.REVIEW
        if moved_away:
            return Outcome.KEEP
        if row.attendance_status != AttendanceStatus.UNMARKED:
            blockers.append(f"{row.student_name} already has attendance recorded.")
            return Outcome.REVIEW
        if payment is None:
            return Outcome.MOVE if moving else Outcome.CANCEL
        bill, charge = payment
        versions.append(f"{bill.id}:{bill.version}")
        entitlement = self.session.scalar(
            select(LessonEntitlementRecord).where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.charge_id == charge.id,
                LessonEntitlementRecord.status != EntitlementStatus.REVERSED,
            )
        )
        if entitlement is not None:
            if row.advance_notice:
                return Outcome.KEEP
            if not moving or entitlement.status != EntitlementStatus.MAKEUP:
                blockers.append(
                    f"{row.student_name} already has a decision. Review it in Missed lessons."
                )
                return Outcome.REVIEW
        if moving:
            return Outcome.MOVE
        if charge.credited_minor or 0 < charge.received_minor < charge.amount_minor:
            blockers.append(
                f"Review the partial or credit-funded payment for {row.student_name} in Billing. "
                "It cannot be carried automatically."
            )
            return Outcome.REVIEW
        if charge.received_minor:
            return Outcome.CARRY
        return Outcome.WAIVE if charge.balance_minor else Outcome.CANCEL

    def _check_overlaps(
        self, source: LessonRecord, times: LessonTimes, student_ids: set[str], blockers: list[str]
    ) -> None:
        overlapping = self.session.scalars(
            select(LessonRecord)
            .join(MonthlyPlanRecord)
            .where(
                LessonRecord.business_id == self.business_id,
                LessonRecord.id != source.id,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
                or_(
                    LessonRecord.is_one_off.is_(True),
                    MonthlyPlanRecord.status == PlanStatus.CONFIRMED,
                ),
                LessonRecord.starts_at < times.ends_at,
                LessonRecord.ends_at > times.starts_at,
            )
        ).all()
        if not overlapping:
            return
        slot_id = self._original_slot(source)
        if slot_id is not None and any(
            self._original_slot(lesson) == slot_id for lesson in overlapping
        ):
            blockers.append("This class already runs at that time.")
        for name in self.session.scalars(
            select(LessonParticipantRecord.student_name)
            .where(
                LessonParticipantRecord.business_id == self.business_id,
                LessonParticipantRecord.lesson_id.in_([row.id for row in overlapping]),
                LessonParticipantRecord.student_id.in_(student_ids),
                LessonParticipantRecord.booking_status == BookingStatus.BOOKED,
                LessonParticipantRecord.source_active.is_(True),
                LessonParticipantRecord.advance_notice.is_(False),
                or_(
                    LessonParticipantRecord.included.is_(True),
                    LessonParticipantRecord.operational_added.is_(True),
                ),
            )
            .distinct()
            .order_by(LessonParticipantRecord.student_name)
        ):
            blockers.append(f"{name} has another lesson at that time.")

    def _original_slot(self, lesson: LessonRecord) -> str | None:
        # A reschedule creates a dated lesson, not a second occurrence in the weekly plan.
        while lesson.is_one_off:
            previous = self.session.scalar(
                select(LessonRecord)
                .join(
                    LessonChangeRecord,
                    (LessonChangeRecord.lesson_id == LessonRecord.id)
                    & (LessonChangeRecord.business_id == LessonRecord.business_id),
                )
                .where(
                    LessonChangeRecord.business_id == self.business_id,
                    LessonChangeRecord.replacement_id == lesson.id,
                )
            )
            if previous is None:
                return None
            lesson = previous
        return lesson.recurring_slot_id

    def _replacement(self, change: PreparedChange, day: date) -> LessonRecord:
        source = change.source
        times = change.times
        assert times is not None
        plan = change.target_plan
        if plan is None:
            business = self.session.get(BusinessRecord, self.business_id)
            assert business is not None
            plan = MonthlyPlanRecord(
                id=str(uuid4()),
                business_id=self.business_id,
                month=day.isoformat()[:7],
                status=PlanStatus.DRAFT.value,
                draft_prepared=False,
                business_timezone=business.timezone,
                currency=business.currency,
            )
            self.session.add(plan)
            self.session.flush()
        elif plan is not change.plan:
            plan.version += 1
            plan.updated_at = datetime.now(UTC)
        replacement = LessonRecord(
            id=str(uuid4()),
            business_id=self.business_id,
            monthly_plan_id=plan.id,
            is_one_off=True,
            title=source.title,
            starts_at=times.starts_at,
            ends_at=times.ends_at,
            local_date=day,
            venue_id=source.venue_id,
            venue_name=source.venue_name,
            participant_count=0,
            class_type_name=source.class_type_name,
            fee_amount_minor=source.fee_amount_minor,
            fee_unit=source.fee_unit,
            fee_scope=source.fee_scope,
            players_per_court=source.players_per_court,
            players_per_coach=source.players_per_coach,
            players_per_court_override=source.players_per_court_override,
            players_per_coach_override=source.players_per_coach_override,
        )
        self.session.add(replacement)
        self.session.flush()
        return replacement
