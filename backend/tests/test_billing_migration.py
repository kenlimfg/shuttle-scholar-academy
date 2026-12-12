from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, select, text

from shuttle_scholar.config import Settings
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ClassTypeRecord,
    ParticipantMoveRecord,
    RecurringSlotRecord,
    StudentRecord,
)


def test_p07_upgrade_preserves_moves_attendance_prices_and_creates_no_financial_records(
    settings: Settings,
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0005_attendance_and_moves")
        prior = MetaData()
        prior.reflect(bind=database.engine)
        with database.session_factory.begin() as session:
            session.add(BusinessRecord(id="academy", name="Academy", timezone="Asia/Singapore"))
            session.flush()
            session.add(StudentRecord(id="student", business_id="academy", name="Student"))
            session.add(
                ClassTypeRecord(
                    id="type",
                    business_id="academy",
                    name="Adults",
                    fee_amount_minor=6500,
                    fee_scope="student",
                    fee_unit="lesson",
                )
            )
            session.execute(
                prior.tables["monthly_plans"]
                .insert()
                .values(
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                    id="plan",
                    business_id="academy",
                    month="2026-12",
                    status="confirmed",
                    version=5,
                    business_timezone="Asia/Singapore",
                    currency="SGD",
                )
            )
            session.flush()
            session.add(
                RecurringSlotRecord(
                    id="slot",
                    business_id="academy",
                    name="Monday",
                    class_type_id="type",
                    weekday=1,
                    start_time="19:00",
                    duration_minutes=60,
                )
            )
            session.flush()
            for lesson_id, local_day in [("original", 7), ("replacement", 14)]:
                starts_at = datetime(2026, 12, local_day, 11, tzinfo=UTC)
                session.flush()
                session.execute(
                    prior.tables["lessons"]
                    .insert()
                    .values(
                        id=lesson_id,
                        business_id="academy",
                        title="Adults",
                        starts_at=starts_at,
                        ends_at=starts_at + timedelta(hours=1),
                        participant_count=0 if local_day == 7 else 1,
                        monthly_plan_id="plan",
                        recurring_slot_id="slot",
                        local_date=date(2026, 12, local_day),
                        class_type_name="Adults",
                        fee_amount_minor=6500,
                        fee_unit="lesson",
                        fee_scope="student",
                        attendance_version=7,
                    )
                )
            session.flush()
            session.execute(
                prior.tables["lesson_participants"]
                .insert()
                .values(
                    source_active=True,
                    included=True,
                    id="root",
                    business_id="academy",
                    lesson_id="original",
                    student_id="student",
                    student_name="Saved student",
                    billing_frequency="after_lesson",
                    fee_amount_minor=6500,
                    fee_duration_minutes=60,
                    booking_status="moved",
                    attendance_status="absent",
                    attendance_note="Move agreed",
                )
            )
            session.flush()
            session.execute(
                prior.tables["lesson_participants"]
                .insert()
                .values(
                    source_active=True,
                    included=True,
                    id="target",
                    business_id="academy",
                    lesson_id="replacement",
                    student_id="student",
                    student_name="Saved student",
                    billing_frequency="after_lesson",
                    fee_amount_minor=6500,
                    fee_duration_minutes=60,
                    root_participant_id="root",
                    operational_added=True,
                )
            )
            session.flush()
            session.add(
                ParticipantMoveRecord(
                    source_participant_id="root",
                    target_participant_id="target",
                    root_participant_id="root",
                    business_id="academy",
                )
            )
        history_tables = ["monthly_plans", "lessons", "lesson_participants", "participant_moves"]
        with database.open_session() as session:
            before = {
                table: list(session.execute(select(prior.tables[table])))
                for table in history_tables
            }
        database.initialize()
        database.initialize()
        with database.open_session() as session:
            for table in history_tables:
                assert list(session.execute(select(prior.tables[table]))) == before[table]
            for table in [
                "bills",
                "charges",
                "receipts",
                "receipt_allocations",
                "billing_requests",
            ]:
                assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0014_lesson_changes"
            )
    finally:
        database.close()
