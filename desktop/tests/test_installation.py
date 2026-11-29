import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from shuttle_scholar.persistence.locking import DataDirectoryLock

from desktop.installation import (
    MANIFEST_NAME,
    DataRetention,
    InstallationService,
    installation_lock,
    installed_data_directory,
    protected_application_directory,
)


@pytest.fixture
def source_bundle(tmp_path: Path) -> Path:
    name = "ShuttleScholar.app" if sys.platform == "darwin" else "ShuttleScholar"
    bundle = tmp_path / "download" / name
    executable = (
        bundle / "Contents" / "MacOS" / "ShuttleScholar"
        if sys.platform == "darwin"
        else bundle / ("ShuttleScholar.exe" if sys.platform == "win32" else "ShuttleScholar")
    )
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"application version one")
    (bundle / "assets").mkdir()
    (bundle / "assets" / "index.html").write_text("frontend version one", encoding="utf-8")
    return bundle


def test_install_records_external_data_and_returns_the_installed_executable(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "applications" / "academy"
    data = tmp_path / "saved-data"
    service = InstallationService(source_bundle, data)

    executable = service.install(target)

    assert executable.read_bytes() == b"application version one"
    assert executable.is_relative_to(target)
    assert installed_data_directory(target / source_bundle.name) == data
    assert installed_data_directory(source_bundle) is None
    assert protected_application_directory(source_bundle) == source_bundle
    assert protected_application_directory(target / source_bundle.name) == target
    assert protected_application_directory(None) is None
    manifest = json.loads((target / MANIFEST_NAME).read_text("utf-8"))
    assert manifest["data_directory"] == str(data)
    assert manifest["platform"] == sys.platform
    assert manifest["inventory"]["assets"] == "directory"
    assert manifest["inventory"]["assets/index.html"].startswith("sha256:")


def test_upgrade_changes_application_and_preserves_both_databases_and_recovery(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    service.install(target)
    for mode in ("sample", "live"):
        (data / f"shuttle-scholar-{mode}.sqlite3").write_bytes(mode.encode())
    recovery = data / "recovery"
    recovery.mkdir()
    archive = recovery / "live-before-upgrade-20261129T120000123456Z-abcdef12.ssbackup"
    archive.write_bytes(b"backup")
    (source_bundle / "assets" / "index.html").write_text("frontend version two", encoding="utf-8")

    service.install(target, upgrade=True)

    assert (
        target / source_bundle.name / "assets" / "index.html"
    ).read_text() == "frontend version two"
    assert (data / "shuttle-scholar-sample.sqlite3").read_bytes() == b"sample"
    assert (data / "shuttle-scholar-live.sqlite3").read_bytes() == b"live"
    assert archive.read_bytes() == b"backup"
    assert not list(tmp_path.glob(".installed.previous-*"))
    assert not list(tmp_path.glob(".installed.stage-*"))


@pytest.mark.parametrize("failure", ["copy", "promotion"])
def test_failed_upgrade_leaves_the_previous_application_usable(
    source_bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    executable = service.install(target)
    manifest_before = (target / MANIFEST_NAME).read_bytes()
    (source_bundle / "assets" / "index.html").write_text("new frontend")
    if failure == "copy":
        monkeypatch.setattr(
            "desktop.installation.shutil.copytree",
            Mock(side_effect=OSError("copy failed")),
        )
    else:
        original_replace = os.replace

        def fail_promotion(source: Path, destination: Path) -> None:
            if Path(source).name.startswith(".installed.stage-"):
                raise OSError("promotion failed")
            original_replace(source, destination)

        monkeypatch.setattr("desktop.installation.os.replace", fail_promotion)

    with pytest.raises(OSError, match="failed"):
        service.install(target, upgrade=True)

    assert executable.read_bytes() == b"application version one"
    assert (target / MANIFEST_NAME).read_bytes() == manifest_before
    assert (
        target / source_bundle.name / "assets" / "index.html"
    ).read_text() == "frontend version one"
    assert not list(tmp_path.glob(".installed.stage-*"))


@pytest.mark.parametrize("operation", ["upgrade", "uninstall"])
@pytest.mark.parametrize(
    "change", ["unknown-root", "unknown-bundle", "modified", "empty-directory"]
)
def test_management_refuses_unrecognized_or_modified_installation_content(
    source_bundle: Path, tmp_path: Path, operation: str, change: str
) -> None:
    target = tmp_path / "installed"
    service = InstallationService(source_bundle, tmp_path / "data")
    executable = service.install(target)
    if change == "unknown-root":
        unrelated = target / "personal-notes.txt"
        unrelated.write_text("keep")
    elif change == "unknown-bundle":
        unrelated = target / source_bundle.name / "personal-notes.txt"
        unrelated.write_text("keep")
    elif change == "modified":
        unrelated = target / source_bundle.name / "assets" / "index.html"
        unrelated.write_text("keep")
    else:
        unrelated = target / source_bundle.name / "personal"
        unrelated.mkdir()

    with pytest.raises(ValueError, match="unrecognized|modified"):
        if operation == "upgrade":
            service.install(target, upgrade=True)
        else:
            service.uninstall(target, DataRetention.DELETE)

    assert unrelated.exists()
    assert executable.exists()


@pytest.mark.parametrize("operation", ["upgrade", "uninstall"])
@pytest.mark.parametrize("lock_type", ["data", "installation"])
def test_management_refuses_a_running_application(
    source_bundle: Path, tmp_path: Path, operation: str, lock_type: str
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    executable = service.install(target)
    lock = (
        DataDirectoryLock(data)
        if lock_type == "data"
        else installation_lock(target / source_bundle.name)
    )
    assert lock is not None
    lock.acquire()
    try:
        with pytest.raises(RuntimeError, match="using this data directory"):
            if operation == "upgrade":
                service.install(target, upgrade=True)
            else:
                service.uninstall(target, DataRetention.KEEP)
        assert executable.exists()
    finally:
        lock.release()


def test_uninstall_keep_preserves_saved_data_and_leaves_stable_locks(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    service.install(target)
    database = data / "shuttle-scholar-live.sqlite3"
    database.write_bytes(b"saved user data")
    unrelated = data / "personal.txt"
    unrelated.write_text("keep")

    service.uninstall(target, DataRetention.KEEP)

    assert not target.exists()
    assert database.read_bytes() == b"saved user data"
    assert unrelated.read_text() == "keep"
    assert (data / "desktop.lock").exists()
    assert (tmp_path / ".installed.shuttle-scholar-lock" / "desktop.lock").exists()


def test_uninstall_delete_removes_sample_live_journals_logs_and_recovery(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    service.install(target)
    for mode in ("sample", "live"):
        for suffix in ("", "-wal", "-shm", "-journal"):
            (data / f"shuttle-scholar-{mode}.sqlite3{suffix}").write_bytes(b"saved")
    for name in ("desktop.log", "desktop.log.1", "desktop.log.2"):
        (data / name).write_text("log")
    recovery = data / "recovery"
    recovery.mkdir()
    (recovery / "live-before-restore-20261129T120000123456Z-abcdef12.ssbackup").write_bytes(
        b"backup"
    )
    damaged = recovery / "sample-damaged-20261129T120000123456Z-abcdef12"
    damaged.mkdir()
    (damaged / "shuttle-scholar-sample.sqlite3").write_bytes(b"damaged")
    (damaged / "shuttle-scholar-sample.sqlite3-wal").write_bytes(b"journal")

    service.uninstall(target, DataRetention.DELETE)

    assert not target.exists()
    assert list(data.iterdir()) == [data / "desktop.lock"]


@pytest.mark.parametrize("location", ["root", "recovery", "damaged"])
def test_delete_refuses_unknown_data_before_removing_any_application_or_data_files(
    source_bundle: Path, tmp_path: Path, location: str
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    executable = service.install(target)
    database = data / "shuttle-scholar-live.sqlite3"
    database.write_bytes(b"saved")
    parent = data
    if location != "root":
        parent = data / "recovery"
    if location == "damaged":
        parent /= "sample-damaged-20261129T120000123456Z-abcdef12"
    parent.mkdir(parents=True, exist_ok=True)
    unrelated = parent / "personal.txt"
    unrelated.write_text("keep")

    with pytest.raises(ValueError, match="unrecognized"):
        service.uninstall(target, DataRetention.DELETE)

    assert executable.exists()
    assert database.read_bytes() == b"saved"
    assert unrelated.read_text() == "keep"


def test_management_rejects_a_different_data_directory(source_bundle: Path, tmp_path: Path) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    InstallationService(source_bundle, data).install(target)
    wrong_service = InstallationService(source_bundle, tmp_path / "other-data")
    with pytest.raises(ValueError, match="recorded data directory"):
        wrong_service.install(target, upgrade=True)
    with pytest.raises(ValueError, match="recorded data directory"):
        wrong_service.uninstall(target, DataRetention.DELETE)
    assert not (tmp_path / "other-data").exists()


def test_install_does_not_take_over_an_existing_directory(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "existing"
    target.mkdir()
    service = InstallationService(source_bundle, tmp_path / "data")
    with pytest.raises(FileExistsError, match="new installation"):
        service.install(target)
    with pytest.raises(ValueError, match="recognized"):
        service.install(target, upgrade=True)
    assert not list(target.iterdir())


@pytest.mark.parametrize(
    "overlap",
    ["source-target", "target-source", "data-target", "target-data", "source-data"],
)
def test_install_refuses_overlapping_paths(
    source_bundle: Path, tmp_path: Path, overlap: str
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    if overlap == "source-target":
        target = source_bundle / "installed"
    elif overlap == "target-source":
        target = source_bundle.parent
    elif overlap == "data-target":
        data = target / "data"
    elif overlap == "target-data":
        target = data / "installed"
    else:
        data = source_bundle / "data"
    with pytest.raises(ValueError, match="separate|outside"):
        InstallationService(source_bundle, data).install(target)


def test_installed_bundle_cannot_uninstall_itself(source_bundle: Path, tmp_path: Path) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    InstallationService(source_bundle, data).install(target)
    service = InstallationService(target / source_bundle.name, data)
    with pytest.raises(ValueError, match="separate downloaded bundle"):
        service.uninstall(target, DataRetention.DELETE)


def test_install_refuses_data_inside_its_persistent_lock_directory(
    source_bundle: Path, tmp_path: Path
) -> None:
    target = tmp_path / "installed"
    data = tmp_path / ".installed.shuttle-scholar-lock" / "business-data"
    with pytest.raises(ValueError, match="separate from the installation lock"):
        InstallationService(source_bundle, data).install(target)
    assert not target.exists()
    assert not data.exists()


def test_manifest_for_a_different_location_is_rejected(source_bundle: Path, tmp_path: Path) -> None:
    target = tmp_path / "installed"
    service = InstallationService(source_bundle, tmp_path / "data")
    service.install(target)
    manifest_file = target / MANIFEST_NAME
    manifest = json.loads(manifest_file.read_text())
    manifest["target_directory"] = str(tmp_path / "elsewhere")
    manifest_file.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="another location"):
        installed_data_directory(target / source_bundle.name)


def _symlink(link: Path, destination: Path, directory: bool = False) -> None:
    try:
        link.symlink_to(destination, target_is_directory=directory)
    except OSError:
        pytest.skip("Creating symbolic links requires platform privileges.")


def test_delete_refuses_a_data_file_symlink(source_bundle: Path, tmp_path: Path) -> None:
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source_bundle, data)
    executable = service.install(target)
    outside = tmp_path / "personal.txt"
    outside.write_text("keep")
    _symlink(data / "shuttle-scholar-live.sqlite3", outside)
    with pytest.raises(ValueError, match="linked"):
        service.uninstall(target, DataRetention.DELETE)
    assert outside.read_text() == "keep"
    assert executable.exists()


def test_install_refuses_a_linked_target_parent(source_bundle: Path, tmp_path: Path) -> None:
    outside = tmp_path / "personal"
    outside.mkdir()
    linked = tmp_path / "linked"
    _symlink(linked, outside, directory=True)
    with pytest.raises(ValueError, match="symbolic links|reparse"):
        InstallationService(source_bundle, tmp_path / "data").install(linked / "installed")
    assert not list(outside.iterdir())


def test_install_refuses_bundle_links_outside_the_bundle(
    source_bundle: Path, tmp_path: Path
) -> None:
    personal = tmp_path / "personal.txt"
    personal.write_text("keep")
    _symlink(source_bundle / "external.txt", personal)
    with pytest.raises(ValueError, match="inside the bundle"):
        InstallationService(source_bundle, tmp_path / "data").install(tmp_path / "installed")


def test_mac_application_bundle_preserves_internal_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("desktop.installation.sys", SimpleNamespace(platform="darwin"))
    source = tmp_path / "download" / "ShuttleScholar.app"
    executable = source / "Contents" / "MacOS" / "ShuttleScholar"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"mac application")
    resources = source / "Contents" / "Resources"
    resources.mkdir()
    (resources / "asset.txt").write_text("asset")
    _symlink(source / "Contents" / "MacOS" / "asset.txt", Path("../Resources/asset.txt"))
    target = tmp_path / "installed"
    data = tmp_path / "data"
    service = InstallationService(source, data)

    installed = service.install(target)

    assert installed == target / "ShuttleScholar.app" / "Contents" / "MacOS" / "ShuttleScholar"
    assert (installed.parent / "asset.txt").is_symlink()
    assert (installed.parent / "asset.txt").read_text() == "asset"
    service.uninstall(target, DataRetention.KEEP)
    assert not target.exists()
