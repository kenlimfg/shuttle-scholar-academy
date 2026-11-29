import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from functools import lru_cache, partial
from pathlib import Path
from typing import BinaryIO, Literal, NoReturn
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Connection

from shuttle_scholar.config import DataMode, Settings
from shuttle_scholar.persistence.locking import DataDirectoryLock

MIGRATION_LOCK = threading.RLock()
MAX_DATABASE_BYTES = 512 * 1024 * 1024
DATABASE_MEMBER = "database.sqlite3"
MANIFEST_MEMBER = "manifest.json"


class InvalidDatabaseError(ValueError):
    pass


def _raise_database_error(error: sqlite3.DatabaseError) -> NoReturn:
    if error.sqlite_errorcode & 255 in {
        sqlite3.SQLITE_ERROR,
        sqlite3.SQLITE_CORRUPT,
        sqlite3.SQLITE_NOTADB,
        sqlite3.SQLITE_SCHEMA,
    }:
        raise InvalidDatabaseError("The database is damaged or has an invalid schema.") from error
    raise error


class BackupManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application: Literal["Shuttle Scholar Academy"] = "Shuttle Scholar Academy"
    format_version: Literal[1] = 1
    data_mode: DataMode
    created_at: datetime
    schema_revision: str
    database_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    database_size: int = Field(gt=0, le=MAX_DATABASE_BYTES)


def migration_configuration() -> Config:
    config = Config()
    directory = Path(__file__).resolve().parents[1] / "migrations"
    config.set_main_option("script_location", str(directory).replace("%", "%%"))
    return config


def database_revision(database_path: Path) -> str | None:
    with closing(
        sqlite3.connect(f"{database_path.resolve().as_uri()}?mode=ro", uri=True)
    ) as source:
        return _read_revision(source)


def _read_revision(connection: sqlite3.Connection) -> str | None:
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if not tables:
        return None
    if "alembic_version" not in tables:
        raise InvalidDatabaseError("The database does not have a recognized application schema.")
    revisions = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    if not revisions and tables == {"alembic_version"}:
        return None
    known_revisions = {
        revision.revision
        for revision in ScriptDirectory.from_config(migration_configuration()).walk_revisions()
    }
    if len(revisions) != 1 or revisions[0][0] not in known_revisions:
        raise InvalidDatabaseError(
            "The database schema is newer than this application or is not recognized."
        )
    revision: str = revisions[0][0]
    return revision


def _schema_signature(connection: Connection) -> str:
    inspector = inspect(connection)
    schema: dict[str, object] = {}
    for table in inspector.get_table_names():
        columns = [
            {
                "name": column["name"],
                "type": str(column["type"]),
                "nullable": column["nullable"],
                "default": column["default"],
                "primary_key": column.get("primary_key"),
            }
            for column in inspector.get_columns(table)
        ]
        schema[table] = {
            "columns": columns,
            "primary_key": inspector.get_pk_constraint(table),
            "foreign_keys": sorted(
                json.dumps(item, sort_keys=True) for item in inspector.get_foreign_keys(table)
            ),
            "unique_constraints": sorted(
                json.dumps(item, sort_keys=True) for item in inspector.get_unique_constraints(table)
            ),
            "checks": sorted(
                json.dumps(item, sort_keys=True) for item in inspector.get_check_constraints(table)
            ),
            "indexes": sorted(
                json.dumps(item, sort_keys=True) for item in inspector.get_indexes(table)
            ),
        }
    schema["explicit_schema_objects"] = [
        tuple(row)
        for row in connection.exec_driver_sql(
            "SELECT type, name, sql FROM sqlite_schema "
            "WHERE type IN ('view', 'trigger', 'index') AND sql IS NOT NULL ORDER BY type, name"
        )
    ]
    return json.dumps(schema, sort_keys=True)


@lru_cache(maxsize=32)
def _expected_schema(revision: str) -> str:
    from shuttle_scholar.persistence.database import Database

    # Replaying trusted migrations verifies historical columns, constraints, and indexes too.
    database = Database(Path(":memory:"))
    try:
        config = migration_configuration()
        with MIGRATION_LOCK, database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, revision)
            return _schema_signature(connection)
    finally:
        database.close()


def validate_database(database_path: Path) -> str:
    database_uri = f"{database_path.resolve().as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(database_uri, uri=True)) as connection:
            connection.execute("PRAGMA trusted_schema = OFF")
            revision = _read_revision(connection)
            if revision is None:
                raise InvalidDatabaseError(
                    "The backup must contain an initialized application database."
                )
            if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise InvalidDatabaseError("The database failed its integrity check.")
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise InvalidDatabaseError("The database contains broken references.")
    except sqlite3.DatabaseError as error:
        _raise_database_error(error)
    engine = create_engine("sqlite://", creator=partial(sqlite3.connect, database_uri, uri=True))
    try:
        with engine.connect() as reflected:
            if _schema_signature(reflected) != _expected_schema(revision):
                raise InvalidDatabaseError(
                    "The database structure does not match its recorded schema revision."
                )
    finally:
        engine.dispose()
    return revision


def _file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _snapshot_database(source_path: Path, destination: Path) -> None:
    with source_path.open("rb") as source_file:
        if source_file.read(16) != b"SQLite format 3\0":
            raise InvalidDatabaseError("The database header is damaged or is not a SQLite file.")
    deadline = time.monotonic() + 15

    def check_deadline(status: int, remaining: int, total: int) -> None:
        if time.monotonic() > deadline:
            raise TimeoutError("The database stayed busy. Stop other activity and try again.")

    with (
        closing(sqlite3.connect(f"{source_path.resolve().as_uri()}?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(destination)) as target,
    ):
        try:
            source.backup(target, pages=256, progress=check_deadline, sleep=0.05)
        except sqlite3.DatabaseError as error:
            _raise_database_error(error)
        target.execute("PRAGMA journal_mode = DELETE")


def create_archive(database_path: Path, destination: Path, data_mode: DataMode) -> Path:
    if not database_path.is_file():
        raise ValueError("There is no saved database to back up. Start the application first.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("A backup already exists at this destination. Choose a new name.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=destination.parent) as temporary:
            snapshot = Path(temporary) / DATABASE_MEMBER
            _snapshot_database(database_path, snapshot)
            revision = validate_database(snapshot)
            manifest = BackupManifest(
                data_mode=data_mode,
                created_at=datetime.now(UTC),
                schema_revision=revision,
                database_sha256=_file_digest(snapshot),
                database_size=snapshot.stat().st_size,
            )
            # Exclusive creation also works on removable filesystems without hard-link support.
            with destination.open("xb") as target:
                created = True
                with ZipFile(target, "w") as archive:
                    archive.writestr(MANIFEST_MEMBER, manifest.model_dump_json(indent=2))
                    archive.write(snapshot, DATABASE_MEMBER)
                target.flush()
                os.fsync(target.fileno())
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
    return destination


def create_recovery_archive(database_path: Path, data_mode: DataMode, reason: str) -> Path:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = (
        database_path.parent
        / "recovery"
        / f"{data_mode.value}-{reason}-{timestamp}-{uuid4().hex[:8]}.ssbackup"
    )
    return create_archive(database_path, destination, data_mode)


class RecoveryService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def _unpack_archive(source: Path, destination: Path, data_mode: DataMode) -> None:
        try:
            with ZipFile(source, "r") as archive:
                members = archive.infolist()
                if len(members) != 2 or {entry.filename for entry in members} != {
                    MANIFEST_MEMBER,
                    DATABASE_MEMBER,
                }:
                    raise ValueError("The backup must contain one manifest and one database.")
                if archive.getinfo(MANIFEST_MEMBER).file_size > 16_384:
                    raise ValueError("The backup manifest is too large.")
                manifest = BackupManifest.model_validate_json(archive.read(MANIFEST_MEMBER))
                if manifest.data_mode != data_mode:
                    raise ValueError(
                        "The backup data mode does not match the selected sample/live mode."
                    )
                if archive.getinfo(DATABASE_MEMBER).file_size != manifest.database_size:
                    raise ValueError("The backup database size does not match its manifest.")
                with archive.open(DATABASE_MEMBER) as database, destination.open("xb") as target:
                    shutil.copyfileobj(database, target)
                if _file_digest(destination) != manifest.database_sha256:
                    raise ValueError("The backup database checksum does not match its manifest.")
                if validate_database(destination) != manifest.schema_revision:
                    raise ValueError("The backup schema revision does not match its manifest.")
        except (BadZipFile, ValidationError, json.JSONDecodeError) as error:
            raise ValueError("This is not a valid Shuttle Scholar backup archive.") from error

    @staticmethod
    def _sidecars(database_path: Path) -> list[Path]:
        return [Path(f"{database_path}{suffix}") for suffix in ("-wal", "-shm", "-journal")]

    @staticmethod
    def _prepare_replacement(database_path: Path) -> None:
        if database_path.is_symlink():
            raise ValueError("Restore requires a database file, not a symbolic link.")
        if database_path.exists():
            with closing(sqlite3.connect(database_path, timeout=1)) as connection:
                checkpoint = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if checkpoint is None or checkpoint[0] != 0:
                    raise RuntimeError("The database is still in use. Stop it before restoring.")
                mode = connection.execute("PRAGMA journal_mode = DELETE").fetchone()
                if mode is None or mode[0] != "delete":
                    raise RuntimeError("The database journal could not be closed safely.")
        if any(path.exists() for path in RecoveryService._sidecars(database_path)):
            raise RuntimeError(
                "Database journal files remain. Close other database tools before restoring."
            )

    @staticmethod
    @contextmanager
    def _lock_damaged_database(database_path: Path) -> Iterator[BinaryIO]:
        # SQLite's pending/reserved/shared byte range also guards files with unreadable headers.
        with database_path.open("r+b") as database_file:
            database_file.seek(0x40000000)
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(database_file.fileno(), msvcrt.LK_NBLCK, 512)
                else:
                    import fcntl

                    fcntl.lockf(
                        database_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB, 512, 0x40000000
                    )
            except OSError as error:
                raise RuntimeError(
                    "The damaged database is still in use. Close other database tools first."
                ) from error
            try:
                yield database_file
            finally:
                database_file.seek(0x40000000)
                if sys.platform == "win32":
                    msvcrt.locking(database_file.fileno(), msvcrt.LK_UNLCK, 512)
                else:
                    fcntl.lockf(database_file.fileno(), fcntl.LOCK_UN, 512, 0x40000000)

    def _replace_damaged_database(self, staged_path: Path) -> Path:
        database_path = self.settings.database_path
        if database_path.is_symlink():
            raise ValueError("Restore requires a database file, not a symbolic link.")
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        preserved_directory = (
            self.settings.data_dir
            / "recovery"
            / f"{self.settings.data_mode.value}-damaged-{timestamp}-{uuid4().hex[:8]}"
        )
        moved_sidecars: list[tuple[Path, Path]] = []
        try:
            with self._lock_damaged_database(database_path) as original:
                preserved_directory.mkdir(parents=True)
                original.seek(0)
                with (preserved_directory / database_path.name).open("xb") as preserved:
                    shutil.copyfileobj(original, preserved)
                    preserved.flush()
                    os.fsync(preserved.fileno())
                for sidecar in self._sidecars(database_path):
                    if sidecar.exists():
                        preserved_path = preserved_directory / sidecar.name
                        sidecar.rename(preserved_path)
                        moved_sidecars.append((sidecar, preserved_path))
            os.replace(staged_path, database_path)
        except BaseException:
            for original_path, preserved_path in reversed(moved_sidecars):
                preserved_path.rename(original_path)
            raise
        return preserved_directory

    def create_backup(self, destination: Path) -> Path:
        destination = destination.expanduser().resolve()
        if destination.suffix.lower() != ".ssbackup":
            raise ValueError("Use the .ssbackup extension for backup archives.")
        if destination.is_relative_to(self.settings.data_dir.resolve()):
            raise ValueError("Save the backup outside the application's data directory.")
        directory_lock = DataDirectoryLock(self.settings.data_dir)
        directory_lock.acquire()
        try:
            return create_archive(self.settings.database_path, destination, self.settings.data_mode)
        finally:
            directory_lock.release()

    def restore_backup(self, source: Path) -> Path | None:
        from shuttle_scholar.persistence.database import Database

        directory_lock = DataDirectoryLock(self.settings.data_dir)
        directory_lock.acquire()
        try:
            with tempfile.TemporaryDirectory(
                prefix=".restore-", dir=self.settings.data_dir
            ) as temporary:
                staged_path = Path(temporary) / DATABASE_MEMBER
                self._unpack_archive(
                    source.expanduser().resolve(), staged_path, self.settings.data_mode
                )
                staged_database = Database(staged_path, data_mode=self.settings.data_mode)
                try:
                    staged_database.initialize()
                finally:
                    staged_database.close()
                with closing(sqlite3.connect(staged_path)) as staged:
                    staged.execute("DELETE FROM sessions")
                    staged.execute("DELETE FROM login_attempts")
                    staged.commit()
                validate_database(staged_path)
                safety_archive = None
                if self.settings.database_path.exists():
                    try:
                        safety_archive = create_recovery_archive(
                            self.settings.database_path, self.settings.data_mode, "before-restore"
                        )
                    except InvalidDatabaseError:
                        return self._replace_damaged_database(staged_path)
                self._prepare_replacement(self.settings.database_path)
                os.replace(staged_path, self.settings.database_path)
                return safety_archive
        finally:
            directory_lock.release()
