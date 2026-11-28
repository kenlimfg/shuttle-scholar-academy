from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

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
def test_upgrade_preserves_existing_p05_lessons_participants_and_plan_snapshots(
    settings: Settings, status: str
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0003_monthly_plans")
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
            session.add(
                MonthlyPlanRecord(
                    id="plan",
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
            session.add(
                LessonParticipantRecord(
                    id="participant",
                    business_id="business",
                    lesson_id="lesson",
                    student_id="student",
                    student_name="Saved student",
                    billing_frequency="after_lesson",
                    source_active=True,
                    included=False,
                )
            )
            session.execute(text("UPDATE monthly_plans SET version = 8 WHERE id = 'plan'"))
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
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
    finally:
        database.close()
