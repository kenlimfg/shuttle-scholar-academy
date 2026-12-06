from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import inspect, text

from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from tests.support import bootstrap_owner
from tests.test_reporting import Reporter


def test_p09_upgrade_preserves_paid_absence_and_all_prior_records(
    settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    def initialize_p09(database: Database) -> None:
        database.path.parent.mkdir(parents=True, exist_ok=True)
        config = Config()
        config.set_main_option(
            "script_location", str(Path(migration_path).parent).replace("%", "%%")
        )
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0007_missed_lesson_reconciliation")

    with monkeypatch.context() as patch:
        patch.setattr(Database, "initialize", initialize_p09)
        with TestClient(
            create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
        ) as client:
            reporter = Reporter(client, bootstrap_owner(client))
            biller = reporter.biller
            biller.planner.source(fee=6500)
            plan = biller.attendance.confirm(biller.planner.generate("2026-12"))
            for bill in biller.detail(biller.generate()).bills:
                biller.bill(biller.pay(bill, bill.id))
            # Build the legacy fixture directly: today's attendance API requires newer tables.
            legacy_database = Database(settings.database_path)
            try:
                with legacy_database.engine.execution_options(write=True).begin() as connection:
                    participant_id = connection.scalar(
                        text(
                            "SELECT id FROM lesson_participants WHERE lesson_id = :lesson LIMIT 1"
                        ),
                        {"lesson": plan.lessons[0].id},
                    )
                    connection.execute(
                        text(
                            "UPDATE lesson_participants SET attendance_status = 'absent' "
                            "WHERE id = :participant"
                        ),
                        {"participant": participant_id},
                    )
                    connection.execute(
                        text(
                            "INSERT INTO lesson_entitlements "
                            "(id, business_id, charge_id, participant_id, student_id, status, "
                            "amount_minor, waived_minor, currency, version) "
                            "SELECT 'legacy-entitlement', charges.business_id, charges.id, "
                            "charges.participant_id, bills.student_id, 'available', "
                            "charges.amount_minor, 0, bills.currency, 1 "
                            "FROM charges JOIN bills ON bills.id = charges.bill_id "
                            "AND bills.business_id = charges.business_id "
                            "WHERE charges.participant_id = :participant"
                        ),
                        {"participant": participant_id},
                    )
            finally:
                legacy_database.close()
    database = Database(settings.database_path)
    try:
        tables = [
            table
            for table in inspect(database.engine).get_table_names()
            if table != "alembic_version"
        ]
        with database.open_session() as session:
            before = {
                table: list(session.execute(text(f"SELECT * FROM {table}"))) for table in tables
            }
        database.initialize()
        database.initialize()
        with database.open_session() as session:
            for table in tables:
                assert list(session.execute(text(f"SELECT * FROM {table}"))) == before[table]
            assert session.scalar(text("SELECT count(*) FROM expenses")) == 0
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0009_participation_types"
            )
    finally:
        database.close()
