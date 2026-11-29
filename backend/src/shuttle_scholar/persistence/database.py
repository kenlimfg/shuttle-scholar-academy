import sqlite3
from pathlib import Path

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from shuttle_scholar.config import DataMode
from shuttle_scholar.persistence.recovery import (
    MIGRATION_LOCK,
    create_recovery_archive,
    database_revision,
    migration_configuration,
)


class Database:
    def __init__(self, database_path: Path, data_mode: DataMode = DataMode.SAMPLE) -> None:
        self.path = database_path
        self.data_mode = data_mode
        self.engine = create_engine(
            URL.create("sqlite", database=str(database_path)),
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        event.listen(self.engine, "connect", self._configure_connection)
        event.listen(self.engine, "begin", self._begin_transaction)
        self.session_factory = sessionmaker(self.engine, expire_on_commit=False)

    @staticmethod
    def _configure_connection(connection: sqlite3.Connection, connection_record: object) -> None:
        connection.isolation_level = None
        connection.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _begin_transaction(connection: Connection) -> None:
        # Reserve the writer before reading state used by a mutation and its version checks.
        statement = (
            "BEGIN IMMEDIATE" if connection.get_execution_options().get("write") else "BEGIN"
        )
        connection.exec_driver_sql(statement)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        config = migration_configuration()
        with MIGRATION_LOCK:
            if self.path.is_file() and self.path.stat().st_size:
                current_revision = database_revision(self.path)
                head = ScriptDirectory.from_config(config).get_current_head()
                if current_revision is not None and current_revision != head:
                    # Snapshot first: SQLite backup waits while a write transaction is open.
                    create_recovery_archive(self.path, self.data_mode, "before-upgrade")
            with self.engine.execution_options(write=True).begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")

    def open_session(self, *, write: bool = False) -> Session:
        session = self.session_factory()
        if write:
            session.connection(execution_options={"write": True})
        return session

    def close(self) -> None:
        self.engine.dispose()
