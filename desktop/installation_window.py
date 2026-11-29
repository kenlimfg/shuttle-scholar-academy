import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from desktop.installation import DataRetention, InstallationService, installed_data_directory


class InstallationWindow:
    def __init__(self, parent: tk.Tk, source_bundle: Path, data_directory: Path) -> None:
        self._source_bundle = source_bundle
        self._data_directory = data_directory
        self._busy = False
        self._results: queue.SimpleQueue[tuple[bool, str]] = queue.SimpleQueue()
        self._window = tk.Toplevel(parent)
        self._window.title("Manage installation")
        self._window.transient(parent)
        self._window.protocol("WM_DELETE_WINDOW", self._close)
        content = ttk.Frame(self._window, padding=24)
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=(
                "Install from this extracted bundle. To upgrade or uninstall, close the installed "
                "launcher and open a separate extracted copy. Saved data stays outside the app."
            ),
            wraplength=480,
        ).pack(anchor="w")
        ttk.Label(content, text=f"New installation data: {data_directory}", wraplength=480).pack(
            anchor="w", pady=(12, 16)
        )
        controls = ttk.Frame(content)
        controls.pack(anchor="w")
        self._install_button = ttk.Button(controls, text="Install…", command=self._install)
        self._install_button.pack(side="left", padx=(0, 8))
        self._upgrade_button = ttk.Button(controls, text="Upgrade…", command=self._upgrade)
        self._upgrade_button.pack(side="left", padx=(0, 8))
        self._uninstall_button = ttk.Button(controls, text="Uninstall…", command=self._uninstall)
        self._uninstall_button.pack(side="left")
        self._status = tk.StringVar(value="Choose an action.")
        ttk.Label(content, textvariable=self._status, wraplength=480).pack(anchor="w", pady=(16, 0))

    def run(self) -> None:
        self._window.grab_set()
        self._window.after(100, self._refresh)
        self._window.wait_window()

    def _close(self) -> None:
        if not self._busy:
            self._window.destroy()

    def _install(self) -> None:
        if self._busy:
            return
        parent = filedialog.askdirectory(
            parent=self._window, title="Choose a parent folder for ShuttleScholarInstallation"
        )
        if not parent:
            return
        target = Path(parent) / "ShuttleScholarInstallation"
        if messagebox.askyesno(
            "Install Shuttle Scholar?",
            f"Install in:\n{target}\n\nKeep saved data in:\n{self._data_directory}",
            parent=self._window,
            default=messagebox.NO,
        ):
            self._begin(target, self._data_directory)

    def _existing_installation(self) -> tuple[Path, Path] | None:
        selected = filedialog.askdirectory(
            parent=self._window, title="Choose the installed ShuttleScholarInstallation folder"
        )
        if not selected:
            return None
        target = Path(selected)
        try:
            data_directory = installed_data_directory(target / self._source_bundle.name)
            if data_directory is None:
                raise ValueError(
                    "Choose a managed installation folder containing installation.json."
                )
            return target, data_directory
        except (OSError, ValueError) as error:
            messagebox.showerror("Unable to read installation", str(error), parent=self._window)
            return None

    def _upgrade(self) -> None:
        if self._busy:
            return
        installation = self._existing_installation()
        if installation is None:
            return
        target, data_directory = installation
        if messagebox.askyesno(
            "Upgrade Shuttle Scholar?",
            f"Replace the application in:\n{target}\n\nPreserve saved data in:\n{data_directory}"
            "\n\nClose the installed launcher first. Save an external backup before upgrading.",
            parent=self._window,
            default=messagebox.NO,
        ):
            self._begin(target, data_directory, upgrade=True)

    def _uninstall(self) -> None:
        if self._busy:
            return
        installation = self._existing_installation()
        if installation is None:
            return
        target, data_directory = installation
        choice = tk.Toplevel(self._window)
        choice.title("Choose what to keep")
        choice.transient(self._window)
        content = ttk.Frame(choice, padding=24)
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=f"Remove the app in:\n{target}\n\nSaved sample and live data:\n{data_directory}",
            wraplength=480,
        ).pack(anchor="w")
        retention = tk.StringVar(value="")
        for value, label in (
            (DataRetention.KEEP, "Keep saved data for reinstalling later"),
            (DataRetention.DELETE, "Delete saved sample/live data and local recovery copies"),
        ):
            ttk.Radiobutton(content, text=label, variable=retention, value=value.value).pack(
                anchor="w", pady=(8, 0)
            )

        def confirm() -> None:
            selected = retention.get()
            if not selected:
                messagebox.showinfo(
                    "Choose data retention", "Choose keep or delete.", parent=choice
                )
                return
            data_retention = DataRetention(selected)
            if data_retention == DataRetention.DELETE and not messagebox.askyesno(
                "Permanently delete saved data?",
                f"Delete saved sample/live records and local recovery copies in:\n{data_directory}"
                "\n\nThis cannot be undone. Backups saved elsewhere are retained.",
                parent=choice,
                default=messagebox.NO,
            ):
                return
            choice.destroy()
            self._window.grab_set()
            self._begin(target, data_directory, retention=data_retention)

        ttk.Button(content, text="Uninstall", command=confirm).pack(side="left", pady=(16, 0))
        ttk.Button(content, text="Cancel", command=choice.destroy).pack(side="left", pady=(16, 0))
        choice.grab_set()
        choice.wait_window()
        self._window.grab_set()

    def _begin(
        self,
        target: Path,
        data_directory: Path,
        *,
        upgrade: bool = False,
        retention: DataRetention | None = None,
    ) -> None:
        if self._busy:
            return
        self._busy = True
        self._status.set("Working. Keep this window open until the operation finishes.")
        threading.Thread(
            target=self._run_operation,
            args=(target, data_directory, upgrade, retention),
            name="shuttle-scholar-installation",
            daemon=False,
        ).start()

    def _run_operation(
        self, target: Path, data_directory: Path, upgrade: bool, retention: DataRetention | None
    ) -> None:
        try:
            service = InstallationService(self._source_bundle, data_directory)
            if retention is not None:
                service.uninstall(target, retention)
                outcome = "kept" if retention == DataRetention.KEEP else "deleted"
                message = f"Application removed. Saved data {outcome} in:\n{data_directory}"
            else:
                executable = service.install(target, upgrade=upgrade)
                action = "Upgraded" if upgrade else "Installed"
                message = f"{action}. Open the application at:\n{executable}"
            self._results.put((True, message))
        except Exception as error:
            self._results.put((False, str(error)))

    def _refresh(self) -> None:
        try:
            succeeded, message = self._results.get_nowait()
        except queue.Empty:
            pass
        else:
            self._busy = False
            self._status.set(message)
            if succeeded:
                messagebox.showinfo("Installation completed", message, parent=self._window)
            else:
                messagebox.showerror("Installation failed", message, parent=self._window)
        for button in (self._install_button, self._upgrade_button, self._uninstall_button):
            button.configure(state="disabled" if self._busy else "normal")
        self._window.after(100, self._refresh)
