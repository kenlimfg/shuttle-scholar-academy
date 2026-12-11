from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, inspect, select, text

from shuttle_scholar.config import Settings
from shuttle_scholar.migrations import __file__ as migration_path
from shuttle_scholar.persistence.database import Database
from tests.test_reconciliation_migration import seed_paid_booking


def test_p09_upgrade_preserves_paid_absence_and_all_prior_records(
    settings: Settings,
) -> None:
    settings.data_dir.mkdir(parents=True)
    database = Database(settings.database_path)
    config = Config()
    config.set_main_option("script_location", str(Path(migration_path).parent).replace("%", "%%"))
    try:
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0007_missed_lesson_reconciliation")
        prior = MetaData()
        prior.reflect(bind=database.engine)
        seed_paid_booking(database, prior)
        with database.engine.execution_options(write=True).begin() as connection:
            connection.execute(
                prior.tables["lesson_entitlements"]
                .insert()
                .values(
                    id="legacy-entitlement",
                    business_id="academy",
                    charge_id="charge",
                    participant_id="booking",
                    student_id="student",
                    status="available",
                    amount_minor=6500,
                    waived_minor=0,
                    currency="SGD",
                    version=1,
                )
            )
        tables = [
            table
            for table in inspect(database.engine).get_table_names()
            if table != "alembic_version"
        ]
        with database.open_session() as session:
            before = {table: list(session.execute(select(prior.tables[table]))) for table in tables}
        database.initialize()
        database.initialize()
        with database.open_session() as session:
            for table in tables:
                assert list(session.execute(select(prior.tables[table]))) == before[table]
            assert session.scalar(text("SELECT count(*) FROM expenses")) == 0
            assert session.scalar(text("PRAGMA foreign_key_check")) is None
            assert (
                session.scalar(text("SELECT version_num FROM alembic_version"))
                == "0011_advance_notice"
            )
    finally:
        database.close()
