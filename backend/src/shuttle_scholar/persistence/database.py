import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker


class Database:
    def __init__(self, database_path: Path) -> None:
        self.path = database_path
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
        migration_directory = Path(__file__).resolve().parents[1] / "migrations"
        config = Config()
        config.set_main_option("script_location", str(migration_directory).replace("%", "%%"))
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
