import argparse
import importlib.metadata
import importlib.util
import json
import platform
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the native desktop application bundle.")
    parser.add_argument("--dist-dir", type=Path)
    options = parser.parse_args()
    desktop_directory = Path(__file__).resolve().parent
    repository_directory = desktop_directory.parent
    output_directory = (options.dist_dir or desktop_directory / "dist").resolve()
    frontend_directory = (
        repository_directory / "frontend" / "dist" / "shuttle-scholar-academy" / "browser"
    )
    migrations_directory = (
        repository_directory / "backend" / "src" / "shuttle_scholar" / "migrations"
    )
    if sys.platform not in {"win32", "darwin"}:
        parser.error("Build this application on Windows or macOS for that platform.")
    if not (frontend_directory / "index.html").is_file():
        parser.error("Build the Angular frontend first with npm run build.")
    if not (migrations_directory / "env.py").is_file():
        parser.error("The packaged database migrations are missing.")
    if importlib.util.find_spec("PyInstaller") is None:
        parser.error("Install the project's packaging dependencies before building.")
    if importlib.util.find_spec("_tkinter") is None:
        parser.error("Use a Python installation that includes Tcl/Tk.")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            str(desktop_directory / "shuttle_scholar.spec"),
            "--noconfirm",
            "--distpath",
            str(output_directory),
            "--workpath",
            str(desktop_directory / "build"),
        ],
        cwd=repository_directory,
        check=True,
    )
    manifest = {
        "schema_version": 1,
        "application_version": importlib.metadata.version("shuttle-scholar-backend"),
        "platform": sys.platform,
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "pyinstaller": importlib.metadata.version("PyInstaller"),
        "signed_release": False,
        "signing_limitation": "No release signing or Apple notarization is configured.",
    }
    (output_directory / "build-info.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
