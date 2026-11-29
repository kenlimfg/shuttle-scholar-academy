import hashlib
import logging
import os
import re
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, ValidationError
from shuttle_scholar.persistence.locking import DataDirectoryLock

MANIFEST_NAME = "installation.json"


class DataRetention(StrEnum):
    KEEP = "keep"
    DELETE = "delete"


class InstallationManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    application: Literal["Shuttle Scholar Academy"] = "Shuttle Scholar Academy"
    format_version: Literal[1] = 1
    platform: str
    target_directory: str
    data_directory: str
    bundle_name: Literal["ShuttleScholar", "ShuttleScholar.app"]
    inventory: dict[str, str]


def _is_link(path: Path) -> bool:
    attributes = path.lstat()
    return stat.S_ISLNK(attributes.st_mode) or bool(
        getattr(attributes, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _checked_path(path: Path) -> Path:
    absolute = Path(os.path.abspath(path.expanduser()))
    for component in (absolute, *absolute.parents):
        if (component.exists() or component.is_symlink()) and _is_link(component):
            raise ValueError(f"Use a path without symbolic links or reparse points: {component}")
    return absolute


def _overlap(first: Path, second: Path) -> bool:
    return first.is_relative_to(second) or second.is_relative_to(first)


def _read_manifest(target: Path) -> InstallationManifest:
    target = _checked_path(target)
    manifest_path = target / MANIFEST_NAME
    if not manifest_path.is_file() or _is_link(manifest_path):
        raise ValueError("The target is not a recognized Shuttle Scholar installation.")
    try:
        manifest = InstallationManifest.model_validate_json(manifest_path.read_text("utf-8"))
    except (ValidationError, ValueError) as error:
        raise ValueError("The installation manifest is invalid; no files were changed.") from error
    if Path(manifest.target_directory) != target or manifest.platform != sys.platform:
        raise ValueError("The installation manifest belongs to another location or platform.")
    data_directory = _checked_path(Path(manifest.data_directory))
    if not Path(manifest.data_directory).is_absolute() or _overlap(target, data_directory):
        raise ValueError("The installation requires a separate absolute data directory.")
    return manifest


def installed_data_directory(bundle: Path) -> Path | None:
    """Return an installed bundle's bound data directory, or None for a downloaded bundle."""
    bundle = _checked_path(bundle)
    manifest_path = bundle.parent / MANIFEST_NAME
    if not manifest_path.exists() and not manifest_path.is_symlink():
        return None
    manifest = _read_manifest(bundle.parent)
    if manifest.bundle_name != bundle.name:
        raise ValueError("The installation manifest does not describe this application bundle.")
    return Path(manifest.data_directory)


def protected_application_directory(bundle: Path | None) -> Path | None:
    """Include the managed container when checking recovery output destinations."""
    if bundle is None:
        return None
    bundle = _checked_path(bundle)
    return bundle.parent if installed_data_directory(bundle) is not None else bundle


def _target_lock(target: Path) -> DataDirectoryLock:
    # Keep a stable lock outside the replaceable bundle and installation container.
    lock_directory = _checked_path(target.parent / f".{target.name}.shuttle-scholar-lock")
    if lock_directory.exists():
        if not lock_directory.is_dir() or any(
            entry.name != "desktop.lock" for entry in lock_directory.iterdir()
        ):
            raise ValueError("The installation lock directory contains unrecognized files.")
    _validate_lock_file(lock_directory)
    return DataDirectoryLock(lock_directory)


def installation_lock(bundle: Path) -> DataDirectoryLock | None:
    """Return the lifetime lock required before starting an installed application."""
    if installed_data_directory(bundle) is None:
        return None
    return _target_lock(_checked_path(bundle).parent)


def _validate_lock_file(directory: Path) -> None:
    lock_file = directory / "desktop.lock"
    if lock_file.exists() or lock_file.is_symlink():
        if _is_link(lock_file) or not lock_file.is_file() or lock_file.stat().st_nlink != 1:
            raise ValueError("The application lock must be a regular file without links.")


@contextmanager
def _held_lock(lock: DataDirectoryLock) -> Iterator[None]:
    lock.acquire()
    try:
        yield
    finally:
        lock.release()


class InstallationService:
    def __init__(self, source_bundle: Path, data_directory: Path) -> None:
        self.source_bundle = _checked_path(source_bundle)
        self.data_directory = _checked_path(data_directory)

    @staticmethod
    def _executable(bundle: Path) -> Path:
        if bundle.name == "ShuttleScholar.app":
            return bundle / "Contents" / "MacOS" / "ShuttleScholar"
        return bundle / ("ShuttleScholar.exe" if sys.platform == "win32" else "ShuttleScholar")

    @staticmethod
    def _inventory(bundle: Path) -> dict[str, str]:
        inventory: dict[str, str] = {}

        def visit(directory: Path) -> None:
            for entry in sorted(directory.iterdir()):
                relative = entry.relative_to(bundle).as_posix()
                if entry.is_symlink():
                    link_target = os.readlink(entry)
                    if Path(link_target).is_absolute() or not entry.resolve().is_relative_to(
                        bundle
                    ):
                        raise ValueError("Application bundle links must stay inside the bundle.")
                    if not entry.exists():
                        raise ValueError("Application bundle links must refer to existing files.")
                    inventory[relative] = f"link:{link_target}"
                elif _is_link(entry):
                    raise ValueError("Application bundles cannot contain reparse points.")
                elif entry.is_dir():
                    inventory[relative] = "directory"
                    visit(entry)
                elif entry.is_file():
                    with entry.open("rb") as source:
                        inventory[relative] = (
                            f"sha256:{hashlib.file_digest(source, 'sha256').hexdigest()}"
                        )
                else:
                    raise ValueError(
                        "Application bundles may contain only regular files and links."
                    )

        visit(bundle)
        return inventory

    def _validate_source(self) -> dict[str, str]:
        expected_name = "ShuttleScholar.app" if sys.platform == "darwin" else "ShuttleScholar"
        if self.source_bundle.name != expected_name or not self.source_bundle.is_dir():
            raise ValueError(f"Select the downloaded {expected_name} application bundle.")
        executable = self._executable(self.source_bundle)
        if not executable.is_file() or _is_link(executable):
            raise ValueError("The source bundle does not contain the application executable.")
        return self._inventory(self.source_bundle)

    def _validate_paths(self, target: Path) -> None:
        _checked_path(self.source_bundle)
        _checked_path(self.data_directory)
        if target == target.parent:
            raise ValueError("Choose a dedicated installation directory.")
        if self.data_directory == self.data_directory.parent:
            raise ValueError("Choose a dedicated data directory.")
        if _overlap(self.source_bundle, target) or _overlap(
            self.source_bundle, self.data_directory
        ):
            raise ValueError("Run installation management from a separate downloaded bundle.")
        if _overlap(target, self.data_directory):
            raise ValueError("Store application data outside the installation directory.")
        lock_directory = target.parent / f".{target.name}.shuttle-scholar-lock"
        if _overlap(lock_directory, self.data_directory) or _overlap(
            lock_directory, self.source_bundle
        ):
            raise ValueError("Keep source and data separate from the installation lock directory.")

    @classmethod
    def _validate_installation(cls, target: Path) -> InstallationManifest:
        manifest = _read_manifest(target)
        if {entry.name for entry in target.iterdir()} != {
            MANIFEST_NAME,
            manifest.bundle_name,
        }:
            raise ValueError("The installation contains unrecognized files; no files were changed.")
        bundle = target / manifest.bundle_name
        if not bundle.is_dir() or _is_link(bundle):
            raise ValueError("The installed application bundle is missing or linked.")
        if cls._inventory(bundle) != manifest.inventory:
            raise ValueError("The installation contains modified or unrecognized files.")
        return manifest

    @staticmethod
    def _data_files(data_directory: Path) -> list[Path]:
        """Validate the complete tree before deleting any saved data."""
        if not data_directory.exists():
            return []
        database_names = {
            f"shuttle-scholar-{mode}.sqlite3{suffix}"
            for mode in ("sample", "live")
            for suffix in ("", "-wal", "-shm", "-journal")
        }
        ordinary_names = database_names | {
            "desktop.lock",
            "desktop.log",
            "desktop.log.1",
            "desktop.log.2",
        }
        recovery_name = (
            r"(?:sample|live)-(?:before-upgrade|before-restore)-"
            r"\d{8}T\d{12}Z-[0-9a-f]{8}\.ssbackup"
        )
        damaged_name = r"(?:sample|live)-damaged-\d{8}T\d{12}Z-[0-9a-f]{8}"
        files: list[Path] = []

        def collect_file(path: Path, allowed: bool) -> None:
            if not allowed or _is_link(path) or not path.is_file():
                raise ValueError(
                    f"The data directory contains unrecognized or linked content: {path.name}"
                )
            if path.name != "desktop.lock":
                files.append(path)

        for entry in data_directory.iterdir():
            if entry.name != "recovery":
                collect_file(entry, entry.name in ordinary_names)
                continue
            if _is_link(entry) or not entry.is_dir():
                raise ValueError("The recovery directory must be a directory without links.")
            for recovered in entry.iterdir():
                if re.fullmatch(damaged_name, recovered.name) and recovered.is_dir():
                    if _is_link(recovered):
                        raise ValueError("Recovery directories cannot be linked.")
                    mode = recovered.name.split("-", 1)[0]
                    for damaged in recovered.iterdir():
                        collect_file(
                            damaged,
                            damaged.name in database_names and f"-{mode}." in damaged.name,
                        )
                    files.append(recovered)
                else:
                    collect_file(
                        recovered,
                        re.fullmatch(recovery_name, recovered.name) is not None,
                    )
            files.append(entry)
        return files

    def install(self, target: Path, upgrade: bool = False) -> Path:
        target = _checked_path(target)
        self._validate_paths(target)
        source_inventory = self._validate_source()
        target.parent.mkdir(parents=True, exist_ok=True)
        with _held_lock(_target_lock(target)):
            if target.exists() and not upgrade:
                raise FileExistsError(
                    "Use a new installation directory, or explicitly request upgrade."
                )
            if upgrade and not target.exists():
                raise ValueError("Upgrade requires an existing installation.")
            if upgrade:
                previous = self._validate_installation(target)
                if Path(previous.data_directory) != self.data_directory:
                    raise ValueError(
                        "Upgrade must retain the installation's recorded data directory."
                    )
            _validate_lock_file(self.data_directory)
            with _held_lock(DataDirectoryLock(self.data_directory)):
                return self._stage_and_install(target, source_inventory, upgrade)

    def _stage_and_install(
        self, target: Path, source_inventory: dict[str, str], upgrade: bool
    ) -> Path:
        stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.stage-", dir=target.parent))
        previous = target.parent / f".{target.name}.previous-{uuid4().hex}"
        try:
            staged_bundle = stage / self.source_bundle.name
            shutil.copytree(self.source_bundle, staged_bundle, symlinks=True)
            if self._inventory(staged_bundle) != source_inventory:
                raise ValueError("The source bundle changed during installation; try again.")
            manifest = InstallationManifest(
                platform=sys.platform,
                target_directory=str(target),
                data_directory=str(self.data_directory),
                bundle_name="ShuttleScholar.app" if sys.platform == "darwin" else "ShuttleScholar",
                inventory=source_inventory,
            )
            (stage / MANIFEST_NAME).write_text(manifest.model_dump_json(indent=2) + "\n", "utf-8")
            if upgrade:
                os.replace(target, previous)
            try:
                os.replace(stage, target)
            except BaseException:
                if upgrade:
                    os.replace(previous, target)
                raise
            if upgrade:
                try:
                    shutil.rmtree(previous)
                except OSError:
                    logging.getLogger(__name__).exception(
                        "Updated application; previous bundle remains at %s", previous
                    )
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        return self._executable(target / self.source_bundle.name)

    def uninstall(self, target: Path, retention: DataRetention) -> None:
        if not isinstance(retention, DataRetention):
            raise ValueError("Choose explicitly whether to keep or delete application data.")
        target = _checked_path(target)
        self._validate_paths(target)
        with _held_lock(_target_lock(target)):
            manifest = self._validate_installation(target)
            if Path(manifest.data_directory) != self.data_directory:
                raise ValueError("Uninstall must use the installation's recorded data directory.")
            _validate_lock_file(self.data_directory)
            with _held_lock(DataDirectoryLock(self.data_directory)):
                files = (
                    self._data_files(self.data_directory)
                    if retention == DataRetention.DELETE
                    else []
                )
                for path in files:
                    if path.is_dir():
                        path.rmdir()
                    else:
                        path.unlink()
                shutil.rmtree(target)
