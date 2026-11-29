import json
import logging
import sys
from pathlib import Path

from desktop.installation import DataRetention, InstallationService


def run_installation(
    source_bundle: Path | None,
    data_directory: Path,
    target: Path,
    *,
    uninstall: bool = False,
    upgrade: bool = False,
    retention: DataRetention | None = None,
    result_file: Path | None = None,
) -> int:
    target = target.expanduser().absolute()
    result: dict[str, object] = {
        "operation": "uninstall" if uninstall else "install",
        "success": False,
        "target": str(target),
        "executable": None,
        "error": None,
    }
    result_stream = None
    try:
        if result_file is not None:
            result_file = result_file.expanduser().resolve()
            protected = [target.resolve(), data_directory.resolve()]
            if source_bundle is not None:
                from desktop.installation import protected_application_directory

                protected.append(protected_application_directory(source_bundle) or source_bundle)
            if any(result_file.is_relative_to(directory) for directory in protected):
                raise ValueError(
                    "Save results outside the data, source, and installation directories."
                )
            result_stream = result_file.open("x", encoding="utf-8")
        if source_bundle is None:
            raise ValueError("Manage installation from an extracted native application bundle.")
        service = InstallationService(source_bundle, data_directory)
        if uninstall:
            if retention is None:
                raise ValueError("Choose whether to keep or delete saved data before uninstalling.")
            service.uninstall(target, retention)
        else:
            result["executable"] = str(service.install(target, upgrade=upgrade))
        result["success"] = True
    except Exception as error:
        logging.getLogger(__name__).exception("Installation management failed")
        result["error"] = str(error)
    finally:
        if result_stream is not None:
            with result_stream:
                json.dump(result, result_stream)
    if sys.stdout is not None:
        print(json.dumps(result))
    elif result_file is None:
        from tkinter import messagebox

        if result["success"]:
            messagebox.showinfo("Installation completed", f"Completed: {target}")
        else:
            messagebox.showerror("Installation failed", str(result["error"]))
    return 0 if result["success"] else 1
