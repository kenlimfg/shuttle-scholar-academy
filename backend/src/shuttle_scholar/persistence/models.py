from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("Database timestamps must include a timezone.")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None else None


class Base(DeclarativeBase):
    pass


class BusinessRecord(Base):
    __tablename__ = "businesses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Singapore")
    currency: Mapped[str] = mapped_column(String(3), default="SGD", server_default="SGD")


class InstallationRecord(Base):
    __tablename__ = "installation"
    __table_args__ = (CheckConstraint("id = 1", name="installation_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), unique=True)


class UserRecord(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('owner', 'coach')", name="user_role"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SessionRecord(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class LoginAttemptRecord(Base):
    __tablename__ = "login_attempts"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer)
    window_started_at: Mapped[datetime] = mapped_column(UTCDateTime())


class LessonRecord(Base):
    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint("participant_count >= 0", name="lesson_nonnegative_participants"),
        CheckConstraint("ends_at > starts_at", name="lesson_positive_duration"),
        ForeignKeyConstraint(
            ["monthly_plan_id", "business_id"],
            ["monthly_plans.id", "monthly_plans.business_id"],
            name="lesson_monthly_plan",
        ),
        ForeignKeyConstraint(
            ["recurring_slot_id", "business_id"],
            ["recurring_slots.id", "recurring_slots.business_id"],
            name="lesson_recurring_slot",
        ),
        UniqueConstraint(
            "business_id", "recurring_slot_id", "local_date", name="lesson_source_date"
        ),
        CheckConstraint(
            "monthly_plan_id IS NULL OR ((recurring_slot_id IS NOT NULL OR is_one_off = 1) "
            "AND local_date IS NOT NULL AND class_type_name IS NOT NULL "
            "AND fee_unit IS NOT NULL AND fee_scope IS NOT NULL)",
            name="lesson_plan_snapshot",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime())
    venue_name: Mapped[str | None] = mapped_column(String(120))
    participant_count: Mapped[int] = mapped_column(Integer)
    monthly_plan_id: Mapped[str | None] = mapped_column(String(36))
    is_one_off: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    creation_fingerprint: Mapped[str | None] = mapped_column(String(64))
    recurring_slot_id: Mapped[str | None] = mapped_column(String(36))
    local_date: Mapped[date | None] = mapped_column(Date)
    class_type_name: Mapped[str | None] = mapped_column(String(120))
    fee_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    fee_unit: Mapped[str | None] = mapped_column(String(10))
    fee_scope: Mapped[str | None] = mapped_column(String(10))
    players_per_court: Mapped[int | None] = mapped_column(BigInteger)
    players_per_coach: Mapped[int | None] = mapped_column(BigInteger)
    source_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    venue_id: Mapped[str | None] = mapped_column(String(36))
    resource_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    attendance_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    players_per_court_override: Mapped[int | None] = mapped_column(BigInteger)
    players_per_coach_override: Mapped[int | None] = mapped_column(BigInteger)


class LessonChangeRecord(Base):
    __tablename__ = "lesson_changes"
    __table_args__ = (
        ForeignKeyConstraint(["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]),
        ForeignKeyConstraint(
            ["replacement_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
    )

    lesson_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    replacement_id: Mapped[str | None] = mapped_column(String(64))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    local_date: Mapped[date] = mapped_column(Date)
    request_hash: Mapped[str] = mapped_column(String(64))
    outcomes: Mapped[list[dict[str, str]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


class LessonResourceRecord(Base):
    __tablename__ = "lesson_resources"
    __table_args__ = (
        ForeignKeyConstraint(["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]),
        ForeignKeyConstraint(["court_id", "business_id"], ["courts.id", "courts.business_id"]),
        ForeignKeyConstraint(["coach_id", "business_id"], ["coaches.id", "coaches.business_id"]),
        UniqueConstraint("lesson_id", "business_id", "court_id"),
        UniqueConstraint("lesson_id", "business_id", "coach_id"),
        CheckConstraint(
            "(court_id IS NOT NULL AND coach_id IS NULL) OR "
            "(court_id IS NULL AND coach_id IS NOT NULL)",
            name="lesson_resource_kind",
        ),
        CheckConstraint("status IN ('proposed', 'confirmed')", name="lesson_resource_status"),
        CheckConstraint("rate_unit IN ('hour', 'lesson')", name="lesson_resource_rate_unit"),
        CheckConstraint("rate_amount_minor >= 0", name="lesson_resource_rate"),
        CheckConstraint(
            "override_unit IN ('hour', 'lesson')", name="lesson_resource_override_unit"
        ),
        CheckConstraint("override_amount_minor >= 0", name="lesson_resource_override_rate"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36))
    lesson_id: Mapped[str] = mapped_column(String(64))
    court_id: Mapped[str | None] = mapped_column(String(36))
    coach_id: Mapped[str | None] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(String(120))
    venue_name: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))
    rate_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    rate_unit: Mapped[str] = mapped_column(String(10))
    override_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    override_unit: Mapped[str | None] = mapped_column(String(10))


class ManagedRecord(Base):
    __abstract__ = True

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:
        return {"version_id_col": cls.version}


class ParticipationTypeRecord(ManagedRecord):
    __tablename__ = "participation_types"
    __table_args__ = (
        CheckConstraint("kind IN ('regular', 'trial', 'ad_hoc')", name="participation_type_kind"),
        UniqueConstraint("business_id", "name", name="participation_type_name"),
    )

    kind: Mapped[str] = mapped_column(String(12))


class ParticipantTypeAssignmentRecord(Base):
    __tablename__ = "participant_type_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(
            ["participation_type_id", "business_id"],
            ["participation_types.id", "participation_types.business_id"],
        ),
    )

    participant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    participation_type_id: Mapped[str] = mapped_column(String(36))


class StudentRecord(ManagedRecord):
    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint("billing_frequency IN ('monthly', 'after_lesson')", name="student_billing"),
    )

    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(254))
    guardian_name: Mapped[str | None] = mapped_column(String(120))
    guardian_phone: Mapped[str | None] = mapped_column(String(50))
    guardian_email: Mapped[str | None] = mapped_column(String(254))
    age_group: Mapped[str | None] = mapped_column(String(50))
    level: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str] = mapped_column(String(2000), default="")
    billing_frequency: Mapped[str] = mapped_column(String(20), default="monthly")


class ClassTypeRecord(ManagedRecord):
    __tablename__ = "class_types"
    __table_args__ = (
        CheckConstraint("fee_amount_minor >= 0", name="class_nonnegative_fee"),
        CheckConstraint("fee_unit IN ('lesson', 'hour')", name="class_fee_unit"),
        CheckConstraint("fee_scope IN ('student', 'lesson')", name="class_fee_scope"),
        CheckConstraint("players_per_court > 0", name="class_court_capacity"),
        CheckConstraint("players_per_coach > 0", name="class_coach_capacity"),
    )

    description: Mapped[str] = mapped_column(String(2000), default="")
    fee_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    fee_unit: Mapped[str] = mapped_column(String(10))
    fee_scope: Mapped[str] = mapped_column(String(10))
    players_per_court: Mapped[int | None] = mapped_column(BigInteger)
    players_per_coach: Mapped[int | None] = mapped_column(BigInteger)


class VenueRecord(ManagedRecord):
    __tablename__ = "venues"

    address: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(String(2000), default="")


class CourtRecord(ManagedRecord):
    __tablename__ = "courts"
    __table_args__ = (
        ForeignKeyConstraint(["venue_id", "business_id"], ["venues.id", "venues.business_id"]),
        CheckConstraint("hourly_rate_minor >= 0", name="court_nonnegative_rate"),
    )

    venue_id: Mapped[str] = mapped_column(String(36))
    court_type: Mapped[str] = mapped_column(String(120))
    hourly_rate_minor: Mapped[int | None] = mapped_column(BigInteger)
    notes: Mapped[str] = mapped_column(String(2000), default="")


class CoachRecord(ManagedRecord):
    __tablename__ = "coaches"
    __table_args__ = (
        CheckConstraint("rate_amount_minor >= 0", name="coach_nonnegative_rate"),
        CheckConstraint("rate_unit IN ('lesson', 'hour')", name="coach_rate_unit"),
    )

    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(254))
    rate_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    rate_unit: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str] = mapped_column(String(2000), default="")


class RecurringSlotCoachRecord(Base):
    __tablename__ = "recurring_slot_coaches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recurring_slot_id", "business_id"],
            ["recurring_slots.id", "recurring_slots.business_id"],
        ),
        ForeignKeyConstraint(["coach_id", "business_id"], ["coaches.id", "coaches.business_id"]),
    )

    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    recurring_slot_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    coach_id: Mapped[str] = mapped_column(String(36), primary_key=True)


class RecurringSlotRecord(ManagedRecord):
    __tablename__ = "recurring_slots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["class_type_id", "business_id"], ["class_types.id", "class_types.business_id"]
        ),
        ForeignKeyConstraint(["venue_id", "business_id"], ["venues.id", "venues.business_id"]),
        CheckConstraint("weekday BETWEEN 1 AND 7", name="slot_weekday"),
        CheckConstraint("duration_minutes BETWEEN 1 AND 1440", name="slot_duration"),
    )

    class_type_id: Mapped[str] = mapped_column(String(36))
    venue_id: Mapped[str | None] = mapped_column(String(36))
    weekday: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[str] = mapped_column(String(5))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str] = mapped_column(String(2000), default="")
    usual_coaches: Mapped[list[RecurringSlotCoachRecord]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by=RecurringSlotCoachRecord.coach_id
    )

    @property
    def usual_coach_ids(self) -> list[str]:
        return [link.coach_id for link in self.usual_coaches]


class StudentEnrolmentRecord(Base):
    __tablename__ = "student_enrolments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        ForeignKeyConstraint(
            ["recurring_slot_id", "business_id"],
            ["recurring_slots.id", "recurring_slots.business_id"],
        ),
    )

    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    recurring_slot_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


class MonthlyPlanRecord(Base):
    __tablename__ = "monthly_plans"
    __table_args__ = (
        UniqueConstraint("business_id", "month", name="monthly_plan_business_month"),
        CheckConstraint("status IN ('draft', 'confirmed')", name="monthly_plan_status"),
        CheckConstraint("version > 0", name="monthly_plan_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    draft_prepared: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Staged corrections live separately from the confirmed rows used by the calendar and ledger.
    revision: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    business_timezone: Mapped[str] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))

    __mapper_args__ = {"version_id_col": version}


class LessonParticipantRecord(Base):
    __tablename__ = "lesson_participants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["lesson_id", "business_id"],
            ["lessons.id", "lessons.business_id"],
            name="participant_lesson",
        ),
        ForeignKeyConstraint(
            ["student_id", "business_id"],
            ["students.id", "students.business_id"],
            name="participant_student",
        ),
        UniqueConstraint(
            "business_id", "lesson_id", "student_id", name="participant_lesson_student"
        ),
        CheckConstraint(
            "billing_frequency IN ('monthly', 'after_lesson')", name="participant_billing"
        ),
        CheckConstraint("kind IN ('regular', 'trial', 'ad_hoc')", name="participant_kind"),
        CheckConstraint(
            "attendance_status IN ('unmarked', 'present', 'absent')", name="participant_attendance"
        ),
        CheckConstraint("booking_status IN ('booked', 'moved')", name="participant_booking"),
        CheckConstraint("fee_amount_minor >= 0", name="participant_fee"),
        CheckConstraint("fee_duration_minutes > 0", name="participant_fee_duration"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(String(64))
    student_id: Mapped[str] = mapped_column(String(36))
    student_name: Mapped[str] = mapped_column(String(120))
    cancelled_before_billing: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0"
    )
    billing_frequency: Mapped[str] = mapped_column(String(20))
    source_active: Mapped[bool] = mapped_column(Boolean, default=True)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    operational_added: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    reply_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    advance_notice: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    kind: Mapped[str] = mapped_column(String(12), default="regular", server_default="regular")
    attendance_status: Mapped[str] = mapped_column(
        String(12), default="unmarked", server_default="unmarked"
    )
    attendance_note: Mapped[str] = mapped_column(String(2000), default="", server_default="")
    booking_status: Mapped[str] = mapped_column(
        String(12), default="booked", server_default="booked"
    )
    root_participant_id: Mapped[str | None] = mapped_column(String(36))
    fee_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    fee_unit: Mapped[str] = mapped_column(String(10), default="lesson", server_default="lesson")
    fee_scope: Mapped[str] = mapped_column(String(10), default="student", server_default="student")
    fee_currency: Mapped[str] = mapped_column(String(3), default="SGD", server_default="SGD")
    fee_duration_minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60")


class ParticipantMoveRecord(Base):
    __tablename__ = "participant_moves"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(
            ["target_participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(
            ["root_participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        UniqueConstraint("target_participant_id", "business_id", name="move_single_predecessor"),
        CheckConstraint("source_participant_id != target_participant_id", name="move_distinct"),
    )

    source_participant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    target_participant_id: Mapped[str] = mapped_column(String(36))
    root_participant_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


class BillRecord(Base):
    __tablename__ = "bills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        UniqueConstraint("business_id", "group_key", name="bill_group"),
        CheckConstraint("billing_frequency IN ('monthly', 'after_lesson')", name="bill_frequency"),
        CheckConstraint("version > 0", name="bill_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    group_key: Mapped[str] = mapped_column(String(120))
    student_id: Mapped[str] = mapped_column(String(36))
    student_name: Mapped[str] = mapped_column(String(120))
    month: Mapped[str] = mapped_column(String(7))
    billing_frequency: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    version: Mapped[int] = mapped_column(Integer, default=1)

    __mapper_args__ = {"version_id_col": version}


class ChargeRecord(Base):
    __tablename__ = "charges"
    __table_args__ = (
        ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
        ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]),
        UniqueConstraint("business_id", "participant_id", name="charge_original_booking"),
        CheckConstraint(
            "amount_minor >= 0 AND fee_amount_minor >= 0 AND court_amount_minor >= 0 "
            "AND amount_minor = fee_amount_minor + court_amount_minor",
            name="charge_amounts",
        ),
        CheckConstraint("split_count > 0", name="charge_split_count"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    bill_id: Mapped[str] = mapped_column(String(36))
    participant_id: Mapped[str] = mapped_column(String(36))
    lesson_id: Mapped[str] = mapped_column(String(64))
    lesson_title: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    fee_amount_minor: Mapped[int] = mapped_column(BigInteger)
    court_amount_minor: Mapped[int] = mapped_column(BigInteger)
    fee_scope: Mapped[str] = mapped_column(String(10))
    split_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


class ReceiptRecord(Base):
    __tablename__ = "receipts"
    __table_args__ = (
        ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
        UniqueConstraint("business_id", "request_key", name="receipt_request"),
        CheckConstraint("amount_minor > 0", name="receipt_positive_amount"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    bill_id: Mapped[str] = mapped_column(String(36))
    request_key: Mapped[str] = mapped_column(String(100))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    note: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))


class ReceiptAllocationRecord(Base):
    __tablename__ = "receipt_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["receipt_id", "business_id"], ["receipts.id", "receipts.business_id"]
        ),
        ForeignKeyConstraint(["charge_id", "business_id"], ["charges.id", "charges.business_id"]),
        CheckConstraint("amount_minor > 0", name="allocation_positive_amount"),
    )

    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    receipt_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    charge_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)


class BillingRequestRecord(Base):
    __tablename__ = "billing_requests"
    __table_args__ = (
        ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
    )

    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    bill_id: Mapped[str] = mapped_column(String(36))
    fingerprint: Mapped[str] = mapped_column(String(64))


class LessonEntitlementRecord(Base):
    __tablename__ = "lesson_entitlements"
    __table_args__ = (
        ForeignKeyConstraint(["charge_id", "business_id"], ["charges.id", "charges.business_id"]),
        ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(
            ["replacement_participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        ForeignKeyConstraint(["target_bill_id", "business_id"], ["bills.id", "bills.business_id"]),
        ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        UniqueConstraint("business_id", "charge_id", name="entitlement_original_charge"),
        CheckConstraint(
            "status IN ('available', 'makeup', 'credit_applied', 'cancelled_unpaid', 'reversed')",
            name="entitlement_status",
        ),
        CheckConstraint("amount_minor >= 0 AND waived_minor >= 0", name="entitlement_amounts"),
        CheckConstraint("version > 0", name="entitlement_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    charge_id: Mapped[str] = mapped_column(String(36))
    participant_id: Mapped[str] = mapped_column(String(36))
    student_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    waived_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    version: Mapped[int] = mapped_column(Integer, default=1)
    replacement_participant_id: Mapped[str | None] = mapped_column(String(36))
    target_bill_id: Mapped[str | None] = mapped_column(String(36))

    __mapper_args__ = {"version_id_col": version}


class CreditAllocationRecord(Base):
    __tablename__ = "credit_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["entitlement_id", "business_id"],
            ["lesson_entitlements.id", "lesson_entitlements.business_id"],
        ),
        ForeignKeyConstraint(["charge_id", "business_id"], ["charges.id", "charges.business_id"]),
        CheckConstraint("amount_minor > 0", name="credit_allocation_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entitlement_id: Mapped[str] = mapped_column(String(36))
    charge_id: Mapped[str] = mapped_column(String(36))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ReconciliationEventRecord(Base):
    __tablename__ = "reconciliation_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["entitlement_id", "business_id"],
            ["lesson_entitlements.id", "lesson_entitlements.business_id"],
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entitlement_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(String(2000))
    actor_id: Mapped[str] = mapped_column(String(36))
    replacement_participant_id: Mapped[str | None] = mapped_column(String(36))
    target_bill_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))
