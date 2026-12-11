from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, text

from shuttle_scholar.config import Settings
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    ClassTypeRecord,
    LessonParticipantRecord,
    LessonRecord,
    MonthlyPlanRecord,
    RecurringSlotRecord,
    StudentRecord,
    VenueRecord,
)


@pytest.mark.parametrize("status", ["draft", "confirmed"])
@pytest.mark.parametrize("initial_revision", ["0003_monthly_plans", "0004_lesson_resources"])
def test_upgrade_preserves_existing_p05_lessons_participants_and_plan_snapshots(
    settings: Settings, status: str, initial_revision: str
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, initial_revision)
        prior = MetaData()
        prior.reflect(bind=database.engine)
        with database.session_factory.begin() as session:
            session.add(BusinessRecord(id="business", name="Existing academy", timezone="UTC"))
            session.flush()
            session.add(
                ClassTypeRecord(
                    id="type",
                    business_id="business",
                    name="Current class",
                    fee_unit="hour",
                    fee_scope="student",
                    fee_amount_minor=9999,
                    players_per_court=9,
                )
            )
            session.add(VenueRecord(id="venue", business_id="business", name="Saved hall"))
            session.add(StudentRecord(id="student", business_id="business", name="Current name"))
            session.execute(
                prior.tables["monthly_plans"]
                .insert()
                .values(
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                    id="plan",
                    version=1,
                    business_id="business",
                    month="2026-12",
                    status=status,
                    business_timezone="Asia/Singapore",
                    currency="SGD",
                )
            )
            session.flush()
            session.add(
                RecurringSlotRecord(
                    id="slot",
                    business_id="business",
                    name="Current class",
                    class_type_id="type",
                    venue_id="venue",
                    weekday=1,
                    start_time="20:00",
                    duration_minutes=120,
                )
            )
            session.flush()
            session.execute(
                text(
                    "INSERT INTO lessons (id,business_id,title,starts_at,ends_at,venue_name,"
                    "participant_count,monthly_plan_id,recurring_slot_id,local_date,class_type_name,"
                    "fee_amount_minor,fee_unit,fee_scope,players_per_court,players_per_coach,"
                    "source_active,is_closed) "
                    "VALUES ('lesson','business','Saved class','2026-12-07 11:00:00.000000',"
                    "'2026-12-07 12:00:00.000000','Saved hall',0,'plan','slot','2026-12-07',"
                    "'Saved type',4000,'lesson','student',6,NULL,1,0)"
                )
            )
            session.execute(
                text(
                    "INSERT INTO lesson_participants "
                    "(id,business_id,lesson_id,student_id,student_name,billing_frequency,"
                    "source_active,included) VALUES ('participant','business','lesson',"
                    "'student','Saved student','after_lesson',1,0)"
                )
            )
            session.execute(text("UPDATE monthly_plans SET version = 8 WHERE id = 'plan'"))
            if initial_revision == "0004_lesson_resources":
                session.execute(text("UPDATE lessons SET venue_id = 'venue' WHERE id = 'lesson'"))
        database.initialize()
        with database.open_session() as session:
            plan = session.get(MonthlyPlanRecord, ("plan", "business"))
            lesson = session.get(LessonRecord, ("lesson", "business"))
            participant = session.get(LessonParticipantRecord, ("participant", "business"))
            assert plan is not None and lesson is not None and participant is not None
            assert plan.status == status and plan.version == 8
            assert plan.business_timezone == "Asia/Singapore" and plan.currency == "SGD"
            assert lesson.title == "Saved class" and lesson.class_type_name == "Saved type"
            assert lesson.starts_at == datetime(2026, 12, 7, 11, tzinfo=UTC)
            assert lesson.ends_at == datetime(2026, 12, 7, 12, tzinfo=UTC)
            assert lesson.fee_amount_minor == 4000 and lesson.fee_unit == "lesson"
            assert lesson.players_per_court == 6 and lesson.players_per_coach is None
            assert lesson.resource_version == 1 and lesson.venue_id == "venue"
            assert lesson.players_per_court_override is None
            assert not participant.included and participant.student_name == "Saved student"
            assert participant.billing_frequency == "after_lesson"
            assert participant.kind == "regular" and participant.booking_status == "booked"
            assert participant.attendance_status == "unmarked" and participant.attendance_note == ""
            assert not participant.operational_added and participant.root_participant_id is None
            assert participant.fee_amount_minor == 4000 and participant.fee_unit == "lesson"
            assert participant.fee_scope == "student" and participant.fee_currency == "SGD"
            assert participant.fee_duration_minutes == 60 and lesson.attendance_version == 1
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
        database.initialize()
        with database.open_session() as session:
            participant = session.get(LessonParticipantRecord, ("participant", "business"))
            assert participant is not None and participant.fee_amount_minor == 4000
            assert participant.fee_duration_minutes == 60 and not participant.included
    finally:
        database.close()
