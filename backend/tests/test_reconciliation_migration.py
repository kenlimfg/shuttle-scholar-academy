from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from shuttle_scholar.config import Settings
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.models import (
    BillRecord,
    BusinessRecord,
    ChargeRecord,
    LessonParticipantRecord,
    LessonRecord,
    ReceiptAllocationRecord,
    ReceiptRecord,
    StudentRecord,
)


def test_p08_upgrade_preserves_financial_records_without_inventing_entitlements(
    settings: Settings,
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0006_charges_and_receipts")
        with database.session_factory.begin() as session:
            session.add(BusinessRecord(id="academy", name="Academy"))
            session.flush()
            session.add(StudentRecord(id="student", business_id="academy", name="Saved student"))
            starts = datetime(2026, 12, 7, 11, tzinfo=UTC)
            session.add(
                LessonRecord(
                    id="lesson",
                    business_id="academy",
                    title="Adults",
                    starts_at=starts,
                    ends_at=starts + timedelta(hours=1),
                    participant_count=1,
                )
            )
            session.flush()
            session.add(
                LessonParticipantRecord(
                    id="booking",
                    business_id="academy",
                    lesson_id="lesson",
                    student_id="student",
                    student_name="Saved student",
                    billing_frequency="monthly",
                    fee_amount_minor=6500,
                    attendance_status="absent",
                    attendance_note="Approved separately later",
                )
            )
            session.add(
                BillRecord(
                    id="bill",
                    business_id="academy",
                    group_key="monthly:student:2026-12:SGD",
                    student_id="student",
                    student_name="Saved student",
                    month="2026-12",
                    billing_frequency="monthly",
                    currency="SGD",
                    version=3,
                )
            )
            session.flush()
            session.add(
                ChargeRecord(
                    id="charge",
                    business_id="academy",
                    bill_id="bill",
                    participant_id="booking",
                    lesson_id="lesson",
                    lesson_title="Adults",
                    starts_at=starts,
                    amount_minor=6500,
                    fee_amount_minor=6500,
                    court_amount_minor=0,
                    fee_scope="student",
                    split_count=1,
                )
            )
            session.add(
                ReceiptRecord(
                    id="receipt",
                    business_id="academy",
                    bill_id="bill",
                    request_key="paid",
                    amount_minor=6500,
                    note="Saved cash",
                )
            )
            session.flush()
            session.add(
                ReceiptAllocationRecord(
                    business_id="academy",
                    receipt_id="receipt",
                    charge_id="charge",
                    amount_minor=6500,
                )
            )
        tables = ["bills", "charges", "receipts", "receipt_allocations", "lesson_participants"]
        with database.open_session() as session:
            before = {
                table: list(session.execute(text(f"SELECT * FROM {table}"))) for table in tables
            }
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0007_missed_lesson_reconciliation")
            command.upgrade(config, "0007_missed_lesson_reconciliation")
        with database.open_session() as session:
            for table in tables:
                assert list(session.execute(text(f"SELECT * FROM {table}"))) == before[table]
            for table in ["lesson_entitlements", "credit_allocations", "reconciliation_events"]:
                assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
    finally:
        database.close()
