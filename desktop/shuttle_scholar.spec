import sys
from pathlib import Path

desktop_directory = Path(SPECPATH)
repository_directory = desktop_directory.parent
frontend_directory = (
    repository_directory / "frontend" / "dist" / "shuttle-scholar-academy" / "browser"
)
migrations_directory = repository_directory / "backend" / "src" / "shuttle_scholar" / "migrations"

analysis = Analysis(
    [str(desktop_directory / "launcher.py")],
    pathex=[str(repository_directory), str(repository_directory / "backend" / "src")],
    binaries=[],
    datas=[
        (str(frontend_directory), "desktop/assets"),
        (str(migrations_directory), "shuttle_scholar/migrations"),
    ],
    hiddenimports=[
        "tzdata",
        "sqlalchemy.dialects.sqlite",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.lifespan.on",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="ShuttleScholar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    target_arch=None,
)
collection = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="ShuttleScholar",
)
if sys.platform == "darwin":
    application = BUNDLE(
        collection,
        name="ShuttleScholar.app",
        bundle_identifier="local.shuttlescholar.academy",
        info_plist={"NSHighResolutionCapable": True},
    )
