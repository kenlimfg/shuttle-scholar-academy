import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import cast
from zipfile import ZipFile

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.auth.dependencies import SESSION_COOKIE
from shuttle_scholar.config import DataMode, Settings
from shuttle_scholar.main import create_app
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.recovery import (
    DATABASE_MEMBER,
    MANIFEST_MEMBER,
    RecoveryService,
    database_revision,
    migration_configuration,
    validate_database,
)
from tests.support import OWNER_EMAIL, OWNER_PASSWORD, bootstrap_owner
from tests.test_reporting import Reporter


def initialize_database(settings: Settings, revision: str = "head") -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_path, data_mode=settings.data_mode)
    try:
        config = migration_configuration()
        with database.engine.execution_options(write=True).begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, revision)
    finally:
        database.close()


def saved_rows(database_path: Path) -> dict[str, list[tuple[object, ...]]]:
    with closing(sqlite3.connect(database_path)) as connection:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {
            table: connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
            for table in tables
            if table not in {"sessions", "login_attempts"}
        }


def unpack_for_inspection(archive_path: Path, destination: Path) -> Path:
    with ZipFile(archive_path) as archive:
        destination.write_bytes(archive.read(DATABASE_MEMBER))
    return destination


def test_backup_restores_financial_history_and_revokes_saved_sessions(
    settings: Settings, tmp_path: Path
) -> None:
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        reporter = Reporter(client, bootstrap_owner(client))
        biller = reporter.biller
        biller.planner.source(fee=6500)
        plan = biller.attendance.confirm(biller.planner.generate("2026-12"))
        for bill in biller.detail(biller.generate()).bills:
            biller.bill(biller.pay(bill, bill.id))
        reporter.approve_absence(plan.lessons[0].id)
        reporter.expense(reporter.create("saved-expense"))
        expected_report = reporter.read()
        saved_token = client.cookies[SESSION_COOKIE]
        assert sum(bill.received_minor for bill in biller.read().bills) == 52000
        assert expected_report.totals[0].unused_credits_minor == 6500
    expected_rows = saved_rows(settings.database_path)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "off-host" / "academy.ssbackup")
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        client.cookies.set(SESSION_COOKIE, saved_token)
        owner = client.get("/api/v1/auth/session").json()
        reporter = Reporter(client, SessionResponse.model_validate(owner))
        reporter.expense(reporter.create("later-expense", amount_minor=9300))
    safety_rows = saved_rows(settings.database_path)
    safety_archive = service.restore_backup(archive)
    assert safety_archive is not None
    assert safety_archive.parent == settings.data_dir / "recovery"
    assert saved_rows(settings.database_path) == expected_rows
    safety_database = unpack_for_inspection(safety_archive, tmp_path / "safety.sqlite3")
    assert saved_rows(safety_database) == safety_rows
    with TestClient(
        create_app(settings=settings), base_url="http://127.0.0.1", client=("127.0.0.1", 1)
    ) as client:
        client.cookies.set(SESSION_COOKIE, saved_token)
        assert client.get("/api/v1/auth/session").status_code == 401
        signed_in = client.post(
            "/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
        assert signed_in.status_code == 200
        reporter = Reporter(client, SessionResponse.model_validate(signed_in.json()))
        assert reporter.read() == expected_report


def test_backup_includes_committed_wal_records_without_uncommitted_edits(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    with closing(sqlite3.connect(settings.database_path)) as writer:
        assert writer.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
        writer.execute(
            "INSERT INTO businesses (id, name, timezone, currency) "
            "VALUES ('saved', 'Committed business', 'Asia/Singapore', 'SGD')"
        )
        writer.commit()
        writer.execute("UPDATE businesses SET name = 'Uncommitted business'")
        archive = RecoveryService(settings).create_backup(tmp_path / "wal.ssbackup")
        snapshot = unpack_for_inspection(archive, tmp_path / "snapshot.sqlite3")
        with closing(sqlite3.connect(snapshot)) as restored:
            assert restored.execute("SELECT name FROM businesses").fetchone() == (
                "Committed business",
            )
            assert restored.execute("SELECT count(*) FROM participation_types").fetchone() == (3,)
            restored.execute(
                "INSERT INTO businesses (id, name, timezone, currency) "
                "VALUES ('after-restore', 'Restored academy', 'UTC', 'SGD')"
            )
            assert restored.execute(
                "SELECT count(*) FROM participation_types WHERE business_id = 'after-restore'"
            ).fetchone() == (3,)
        writer.rollback()
    validate_database(snapshot)


def test_restore_into_fresh_directory_upgrades_historical_database(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings, "0001_local_accounts")
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute(
            "INSERT INTO businesses (id, name, timezone) VALUES ('legacy', 'Old academy', 'UTC')"
        )
        connection.commit()
    archive = RecoveryService(settings).create_backup(tmp_path / "old.ssbackup")
    restored = Settings(data_dir=tmp_path / "new-installation")
    assert RecoveryService(restored).restore_backup(archive) is None
    assert validate_database(restored.database_path) == "0009_participation_types"
    with closing(sqlite3.connect(restored.database_path)) as connection:
        assert connection.execute("SELECT name, timezone, currency FROM businesses").fetchone() == (
            "Old academy",
            "UTC",
            "SGD",
        )
    assert database_revision(settings.database_path) == "0001_local_accounts"
    assert not list(restored.data_dir.glob(".restore-*"))


def test_upgrade_backup_and_transaction_rollback_preserve_failed_migration(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(settings, "0007_missed_lesson_reconciliation")
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute(
            "INSERT INTO businesses (id, name, timezone, currency) "
            "VALUES ('existing', 'Preserved academy', 'UTC', 'SGD')"
        )
        connection.commit()
    original_rows = saved_rows(settings.database_path)
    original_upgrade = command.upgrade

    def failing_upgrade(config: Config, revision: str) -> None:
        if revision != "head":
            original_upgrade(config, revision)
            return
        connection = cast(Connection, config.attributes["connection"])
        connection.exec_driver_sql("CREATE TABLE incomplete_migration (id INTEGER)")
        connection.exec_driver_sql("UPDATE businesses SET name = 'Interrupted change'")
        raise RuntimeError("Injected migration failure")

    database = Database(settings.database_path)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(command, "upgrade", failing_upgrade)
            with pytest.raises(RuntimeError, match="Injected migration"):
                database.initialize()
        assert saved_rows(settings.database_path) == original_rows
        archives = list((settings.data_dir / "recovery").glob("*before-upgrade*.ssbackup"))
        assert len(archives) == 1
        snapshot = unpack_for_inspection(archives[0], tmp_path / "before-upgrade.sqlite3")
        assert saved_rows(snapshot) == original_rows
        assert validate_database(snapshot) == "0007_missed_lesson_reconciliation"
        database.initialize()
        assert database_revision(settings.database_path) == "0009_participation_types"
        count_after_upgrade = len(list((settings.data_dir / "recovery").iterdir()))
        database.initialize()
        assert len(list((settings.data_dir / "recovery").iterdir())) == count_after_upgrade
    finally:
        database.close()


def test_migration_does_not_run_if_safety_backup_fails(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(settings, "0007_missed_lesson_reconciliation")
    before = settings.database_path.read_bytes()

    def backup_unavailable(database_path: Path, data_mode: DataMode, reason: str) -> Path:
        raise OSError("The recovery disk is full")

    monkeypatch.setattr(
        "shuttle_scholar.persistence.database.create_recovery_archive", backup_unavailable
    )
    database = Database(settings.database_path)
    try:
        with pytest.raises(OSError, match="disk is full"):
            database.initialize()
    finally:
        database.close()
    assert settings.database_path.read_bytes() == before


@pytest.mark.parametrize(
    "damage",
    [
        "checksum",
        "mode",
        "future_schema",
        "schema_mismatch",
        "missing_table",
        "extra_index",
        "foreign_key",
        "corrupt_database",
        "unknown_format",
        "extra_member",
    ],
)
def test_invalid_archives_preserve_existing_data(
    settings: Settings, tmp_path: Path, damage: str
) -> None:
    initialize_database(settings)
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute(
            "INSERT INTO businesses (id, name, timezone, currency) "
            "VALUES ('existing', 'Existing academy', 'UTC', 'SGD')"
        )
        connection.execute("INSERT INTO installation (id, business_id) VALUES (1, 'existing')")
        connection.commit()
    service = RecoveryService(settings)
    source = service.create_backup(tmp_path / "source.ssbackup")
    with ZipFile(source) as archive:
        manifest = cast(dict[str, object], json.loads(archive.read(MANIFEST_MEMBER)))
        database_bytes = archive.read(DATABASE_MEMBER)
    if damage == "checksum":
        manifest["database_sha256"] = "0" * 64
    elif damage == "mode":
        manifest["data_mode"] = "live"
    elif damage == "schema_mismatch":
        manifest["schema_revision"] = "0007_missed_lesson_reconciliation"
    elif damage == "unknown_format":
        manifest["format_version"] = 999
    elif damage in {
        "future_schema",
        "missing_table",
        "extra_index",
        "foreign_key",
        "corrupt_database",
    }:
        damaged_database = tmp_path / "damaged.sqlite3"
        damaged_database.write_bytes(database_bytes)
        statements = {
            "future_schema": "UPDATE alembic_version SET version_num = '9999_future'",
            "missing_table": "DROP TABLE expenses",
            "extra_index": "CREATE UNIQUE INDEX changed_user_rule ON users (length(display_name))",
            "foreign_key": "UPDATE installation SET business_id = 'missing'",
        }
        if damage == "corrupt_database":
            database_bytes = b"This is not a SQLite database."
        else:
            with closing(sqlite3.connect(damaged_database)) as connection:
                connection.execute(statements[damage])
                connection.commit()
            database_bytes = damaged_database.read_bytes()
        manifest["database_sha256"] = hashlib.sha256(database_bytes).hexdigest()
        manifest["database_size"] = len(database_bytes)
    damaged_archive = tmp_path / "invalid.ssbackup"
    with ZipFile(damaged_archive, "w") as archive:
        archive.writestr(MANIFEST_MEMBER, json.dumps(manifest))
        archive.writestr(DATABASE_MEMBER, database_bytes)
        if damage == "extra_member":
            archive.writestr("../unexpected.txt", "Must not be extracted")
    before = settings.database_path.read_bytes()
    with pytest.raises(ValueError):
        service.restore_backup(damaged_archive)
    assert settings.database_path.read_bytes() == before
    assert not list(settings.data_dir.glob(".restore-*"))
    assert not (tmp_path / "unexpected.txt").exists()
    assert not (settings.data_dir / "recovery").exists()
    service.create_backup(tmp_path / "after-failure.ssbackup")


def test_backup_requires_separate_destination_and_never_overwrites(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    with pytest.raises(ValueError, match="outside"):
        service.create_backup(settings.data_dir / "backup.ssbackup")
    with pytest.raises(ValueError, match="extension"):
        service.create_backup(tmp_path / "database.sqlite3")
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    contents = archive.read_bytes()
    with pytest.raises(FileExistsError):
        service.create_backup(archive)
    assert archive.read_bytes() == contents


def test_running_application_prevents_backup_and_restore(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    with TestClient(create_app(settings=settings)):
        with pytest.raises(RuntimeError, match="already using"):
            service.restore_backup(archive)
        with pytest.raises(RuntimeError, match="already using"):
            service.create_backup(tmp_path / "running.ssbackup")
    assert service.restore_backup(archive) is not None


def test_restore_checkpoints_stopped_wal_and_preserves_its_committed_data(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "before.ssbackup")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, sqlite3, sys; "
            "database = sqlite3.connect(sys.argv[1]); "
            "database.execute('PRAGMA journal_mode=WAL'); "
            "database.execute('PRAGMA wal_autocheckpoint=0'); "
            'database.execute("INSERT INTO businesses (id, name, timezone, currency) '
            "VALUES ('wal', 'Committed in WAL', 'UTC', 'SGD')\"); "
            "database.commit(); os._exit(0)",
            str(settings.database_path),
        ],
        check=False,
        timeout=10,
    )
    assert result.returncode == 0
    assert Path(f"{settings.database_path}-wal").is_file()
    safety_archive = service.restore_backup(archive)
    assert safety_archive is not None
    safety_database = unpack_for_inspection(safety_archive, tmp_path / "wal-safety.sqlite3")
    with closing(sqlite3.connect(safety_database)) as connection:
        assert connection.execute("SELECT name FROM businesses").fetchone() == ("Committed in WAL",)
    with closing(sqlite3.connect(settings.database_path)) as connection:
        assert connection.execute("SELECT count(*) FROM businesses").fetchone() == (0,)
    assert not Path(f"{settings.database_path}-wal").exists()
    assert not Path(f"{settings.database_path}-shm").exists()


def test_orphan_sidecars_are_not_reused_by_restored_database(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    archive = RecoveryService(settings).create_backup(tmp_path / "saved.ssbackup")
    target = Settings(data_dir=tmp_path / "new")
    target.data_dir.mkdir()
    sidecar = Path(f"{target.database_path}-wal")
    sidecar.write_bytes(b"Orphan journal")
    with pytest.raises(RuntimeError, match="journal files remain"):
        RecoveryService(target).restore_backup(archive)
    assert not target.database_path.exists()
    assert sidecar.read_bytes() == b"Orphan journal"


def test_replace_failure_leaves_current_data_and_recovery_archive(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    before = settings.database_path.read_bytes()

    def failed_replace(source: Path, destination: Path) -> None:
        raise OSError("Replacement failed")

    monkeypatch.setattr("shuttle_scholar.persistence.recovery.os.replace", failed_replace)
    with pytest.raises(OSError, match="Replacement failed"):
        service.restore_backup(archive)
    assert settings.database_path.read_bytes() == before
    assert len(list((settings.data_dir / "recovery").glob("*before-restore*.ssbackup"))) == 1
    service.create_backup(tmp_path / "after-failure.ssbackup")


def test_newer_schema_is_rejected_before_startup_changes(settings: Settings) -> None:
    initialize_database(settings)
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute("UPDATE alembic_version SET version_num = '9999_future'")
        connection.commit()
    before = settings.database_path.read_bytes()
    database = Database(settings.database_path)
    try:
        with pytest.raises(ValueError, match="newer"):
            database.initialize()
    finally:
        database.close()
    assert settings.database_path.read_bytes() == before
    assert not (settings.data_dir / "recovery").exists()


def test_constraint_order_does_not_reject_healthy_schema(
    settings: Settings, tmp_path: Path
) -> None:
    initialize_database(settings)
    first = "CONSTRAINT lesson_positive_duration CHECK (ends_at > starts_at)"
    second = "CONSTRAINT lesson_nonnegative_participants CHECK (participant_count >= 0)"
    with closing(sqlite3.connect(settings.database_path)) as connection:
        statement = connection.execute(
            "SELECT sql FROM sqlite_schema WHERE name = 'lessons'"
        ).fetchone()[0]
        assert first in statement and second in statement
        reordered = statement.replace(first, "__first_check__").replace(second, first)
        reordered = reordered.replace("__first_check__", second)
        connection.execute("PRAGMA writable_schema = ON")
        connection.execute("UPDATE sqlite_schema SET sql = ? WHERE name = 'lessons'", (reordered,))
        connection.commit()
    archive = RecoveryService(settings).create_backup(tmp_path / "reordered.ssbackup")
    assert RecoveryService(Settings(data_dir=tmp_path / "restored")).restore_backup(archive) is None


@pytest.mark.parametrize("damage", ["unreadable", "invalid_references"])
def test_restore_preserves_damaged_current_database_before_replacing_it(
    settings: Settings, tmp_path: Path, damage: str
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    if damage == "unreadable":
        settings.database_path.write_bytes(b"Damaged original database")
    else:
        with closing(sqlite3.connect(settings.database_path)) as connection:
            connection.execute("INSERT INTO installation (id, business_id) VALUES (1, 'missing')")
            connection.commit()
    before = settings.database_path.read_bytes()
    preserved = service.restore_backup(archive)
    assert preserved is not None and preserved.is_dir()
    assert (preserved / settings.database_path.name).read_bytes() == before
    assert validate_database(settings.database_path) == "0009_participation_types"


@pytest.mark.parametrize("fail_replacement", [False, True])
def test_damaged_restore_retains_sidecars_and_rolls_them_back_if_replacement_fails(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_replacement: bool
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    damaged_bytes = b"Damaged original database"
    settings.database_path.write_bytes(damaged_bytes)
    sidecars = [
        Path(f"{settings.database_path}{suffix}") for suffix in ("-wal", "-shm", "-journal")
    ]
    for sidecar in sidecars:
        sidecar.write_bytes(b"Original sidecar")

    def failed_replace(source: Path, destination: Path) -> None:
        raise OSError("Replacement failed")

    if fail_replacement:
        monkeypatch.setattr("shuttle_scholar.persistence.recovery.os.replace", failed_replace)
        with pytest.raises(OSError, match="Replacement failed"):
            service.restore_backup(archive)
        assert settings.database_path.read_bytes() == damaged_bytes
        for sidecar in sidecars:
            assert sidecar.read_bytes() == b"Original sidecar"
    else:
        preserved = service.restore_backup(archive)
        assert preserved is not None and preserved.is_dir()
        assert (preserved / settings.database_path.name).read_bytes() == damaged_bytes
        for sidecar in sidecars:
            assert (preserved / sidecar.name).read_bytes() == b"Original sidecar"
            assert not sidecar.exists()
        validate_database(settings.database_path)


def test_permission_failure_does_not_trigger_damaged_database_replacement(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    before = settings.database_path.read_bytes()

    def backup_denied(database_path: Path, data_mode: DataMode, reason: str) -> Path:
        raise PermissionError("Cannot write the safety copy")

    monkeypatch.setattr(
        "shuttle_scholar.persistence.recovery.create_recovery_archive", backup_denied
    )
    with pytest.raises(PermissionError, match="safety copy"):
        service.restore_backup(archive)
    assert settings.database_path.read_bytes() == before
    assert not (settings.data_dir / "recovery").exists()


def test_damaged_restore_refuses_active_sqlite_process(settings: Settings, tmp_path: Path) -> None:
    initialize_database(settings)
    service = RecoveryService(settings)
    archive = service.create_backup(tmp_path / "saved.ssbackup")
    with closing(sqlite3.connect(settings.database_path)) as connection:
        connection.execute("INSERT INTO installation (id, business_id) VALUES (1, 'missing')")
        connection.commit()
    before = settings.database_path.read_bytes()
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sqlite3, sys; database = sqlite3.connect(sys.argv[1]); "
            "database.execute('BEGIN IMMEDIATE'); print('ready', flush=True); "
            "sys.stdin.read(); database.rollback(); database.close()",
            str(settings.database_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None and process.stdout.readline().strip() == "ready"
        with pytest.raises(RuntimeError, match="still in use"):
            service.restore_backup(archive)
        assert settings.database_path.read_bytes() == before
    finally:
        process.communicate("", timeout=10)
    assert process.returncode == 0
