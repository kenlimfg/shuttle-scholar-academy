import logging
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from shuttle_scholar.persistence.recovery import RecoveryService

from desktop.installation import installed_data_directory, protected_application_directory
from desktop.server import DesktopServer, ServerState


class LauncherWindow:
    def __init__(
        self,
        controller: DesktopServer,
        allow_lan: bool = False,
        installed_directory: Path | None = None,
    ) -> None:
        self._controller = controller
        self._installed_directory = installed_directory
        self._installation_root = (
            installed_directory.parent
            if installed_directory is not None
            and installed_data_directory(installed_directory) is not None
            else None
        )
        self._installation_button: ttk.Button | None = None
        self._closing = False
        self._recovering = False
        self._recovery_message = ""
        self._recovery_results: queue.SimpleQueue[tuple[bool, str]] = queue.SimpleQueue()
        self._window = tk.Tk()
        self._window.title("Shuttle Scholar")
        self._window.minsize(520, 560)
        self._window.protocol("WM_DELETE_WINDOW", self._close)
        self._status = tk.StringVar(value="Stopped")
        self._local_address = tk.StringVar(value="Start the application to open your schedule.")
        self._phone_addresses = tk.StringVar(value="Phone access is off.")
        self._allow_lan = tk.BooleanVar(value=allow_lan)
        self._build_window()
        self._refresh()

    def run(self) -> None:
        self._window.mainloop()

    def _build_window(self) -> None:
        content = ttk.Frame(self._window, padding=24)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=1)
        ttk.Label(content, text="Shuttle Scholar", font=("TkDefaultFont", 18, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(content, text=f"{self._controller.settings.data_mode.value.title()} data").grid(
            row=1, column=0, sticky="w", pady=(4, 16)
        )
        ttk.Label(content, textvariable=self._status, wraplength=470).grid(
            row=2, column=0, sticky="w", pady=(0, 12)
        )
        controls = ttk.Frame(content)
        controls.grid(row=3, column=0, sticky="w", pady=(0, 16))
        self._start_button = ttk.Button(controls, text="Start", command=self._start)
        self._start_button.pack(side="left", padx=(0, 8))
        self._open_button = ttk.Button(controls, text="Open application", command=self._open)
        self._open_button.pack(side="left", padx=(0, 8))
        self._stop_button = ttk.Button(controls, text="Stop", command=self._stop)
        self._stop_button.pack(side="left")
        ttk.Entry(content, textvariable=self._local_address, state="readonly").grid(
            row=4, column=0, sticky="ew", pady=(0, 16)
        )
        self._lan_checkbox = ttk.Checkbutton(
            content,
            text="Allow phones on this trusted network",
            variable=self._allow_lan,
        )
        self._lan_checkbox.grid(row=5, column=0, sticky="w")
        ttk.Label(
            content,
            text=(
                "Phone access uses HTTP. Use sample data on a trusted private network. "
                "Set up your account on this computer first. "
                "After changing networks, stop and start to refresh the phone address."
            ),
            wraplength=470,
        ).grid(row=6, column=0, sticky="w", pady=(6, 8))
        ttk.Entry(content, textvariable=self._phone_addresses, state="readonly").grid(
            row=7, column=0, sticky="ew"
        )
        ttk.Label(
            content,
            text="Keep this computer awake and this launcher open while using the application.",
            wraplength=470,
        ).grid(row=8, column=0, sticky="w", pady=(16, 0))
        ttk.Separator(content).grid(row=9, column=0, sticky="ew", pady=16)
        ttk.Label(content, text="Data directory").grid(row=10, column=0, sticky="w")
        data_directory = tk.StringVar(value=str(self._controller.settings.data_dir))
        ttk.Entry(content, textvariable=data_directory, state="readonly").grid(
            row=11, column=0, sticky="ew", pady=(4, 8)
        )
        self._data_directory = data_directory
        recovery_controls = ttk.Frame(content)
        recovery_controls.grid(row=12, column=0, sticky="w")
        self._backup_button = ttk.Button(
            recovery_controls, text="Save backup", command=self._backup
        )
        self._backup_button.pack(side="left", padx=(0, 8))
        self._restore_button = ttk.Button(
            recovery_controls, text="Restore backup", command=self._restore
        )
        self._restore_button.pack(side="left")
        ttk.Label(
            content,
            text=(
                "Stop the application before saving or restoring a backup. "
                "Keep a backup on another device or in secure off-host storage. "
                "Backups contain private business and account data; they are not encrypted."
            ),
            wraplength=470,
        ).grid(row=13, column=0, sticky="w", pady=(8, 0))
        self._build_installation_controls(content)

    def _build_installation_controls(self, parent: ttk.Frame) -> None:
        content = ttk.Frame(parent)
        content.grid(row=14, column=0, sticky="ew", pady=(16, 0))
        if self._installation_root is not None:
            ttk.Label(content, text="Installed", font=("TkDefaultFont", 10, "bold")).pack(
                anchor="w"
            )
            ttk.Label(content, text=f"Location: {self._installation_root}", wraplength=470).pack(
                anchor="w", pady=(4, 0)
            )
            ttk.Label(
                content,
                text=(
                    "To upgrade or uninstall, close this launcher and open a separate extracted "
                    "bundle. Choose Manage installation there, then select the location above."
                ),
                wraplength=470,
            ).pack(anchor="w", pady=(4, 0))
        elif self._installed_directory is not None:
            ttk.Label(content, text="Extracted copy", font=("TkDefaultFont", 10, "bold")).pack(
                anchor="w"
            )
            self._installation_button = ttk.Button(
                content, text="Manage installation", command=self._manage_installation
            )
            self._installation_button.pack(anchor="w", pady=(4, 0))
        else:
            ttk.Label(content, text="Development launcher").pack(anchor="w")

    def _start(self) -> None:
        if self._recovering or self._closing:
            return
        try:
            self._controller.start(allow_lan=self._allow_lan.get())
        except Exception as error:
            messagebox.showerror("Unable to start", str(error), parent=self._window)

    def _manage_installation(self) -> None:
        if not self._can_recover() or self._installation_root is not None:
            return
        if self._installed_directory is None:
            messagebox.showinfo(
                "Native bundle required",
                "Open an extracted native application bundle to manage installation.",
                parent=self._window,
            )
            return
        from desktop.installation_window import InstallationWindow

        self._recovering = True
        self._recovery_message = "Managing installation…"
        logger = logging.getLogger()
        for handler in logger.handlers[:]:
            if isinstance(handler, RotatingFileHandler):
                logger.removeHandler(handler)
                handler.close()
        try:
            InstallationWindow(
                self._window, self._installed_directory, self._controller.settings.data_dir
            ).run()
        finally:
            from desktop.launcher import configure_logging

            self._recovering = False
            configure_logging(self._controller.settings.data_dir)

    def _open(self) -> None:
        address = self._controller.status.local_url
        if address is not None and not webbrowser.open(address):
            messagebox.showinfo(
                "Open your browser",
                f"Open this address in your browser:\n{address}",
                parent=self._window,
            )

    def _stop(self) -> None:
        self._controller.request_stop()

    def _close(self) -> None:
        self._closing = True
        self._controller.request_stop()

    def _can_recover(self) -> bool:
        return (
            not self._recovering
            and not self._closing
            and self._controller.status.state in {ServerState.STOPPED, ServerState.FAILED}
        )

    def _backup(self) -> None:
        if not self._can_recover():
            return
        path = filedialog.asksaveasfilename(
            parent=self._window,
            title="Save backup outside the application data directory",
            defaultextension=".ssbackup",
            initialfile=(
                f"shuttle-scholar-{self._controller.settings.data_mode.value}-"
                f"{datetime.now():%Y%m%d-%H%M%S}.ssbackup"
            ),
            filetypes=[("Shuttle Scholar backup", "*.ssbackup")],
        )
        if path:
            self._begin_recovery(Path(path), restore=False)

    def _restore(self) -> None:
        if not self._can_recover():
            return
        path = filedialog.askopenfilename(
            parent=self._window,
            title="Choose a backup to restore",
            filetypes=[("Shuttle Scholar backup", "*.ssbackup")],
        )
        if path and messagebox.askyesno(
            "Replace current data?",
            f"Restore this backup?\n{path}\n\n"
            f"This replaces the current {self._controller.settings.data_mode.value} data in:\n"
            f"{self._controller.settings.data_dir}\n\n"
            "A recovery copy of existing data will be saved first. "
            "Everyone will need to sign in again.",
            parent=self._window,
            default=messagebox.NO,
        ):
            self._begin_recovery(Path(path), restore=True)

    def _begin_recovery(self, path: Path, restore: bool) -> None:
        if not self._can_recover():
            return
        path = path.expanduser().resolve()
        protected_directory = protected_application_directory(self._installed_directory)
        if (
            not restore
            and protected_directory is not None
            and path.is_relative_to(protected_directory)
        ):
            messagebox.showerror(
                "Unable to save backup",
                "Save backups outside the application bundle.",
                parent=self._window,
            )
            return
        self._recovering = True
        self._recovery_message = "Restoring backup…" if restore else "Saving backup…"
        threading.Thread(
            target=self._run_recovery,
            args=(path, restore),
            name="shuttle-scholar-recovery",
            daemon=False,
        ).start()

    def _run_recovery(self, path: Path, restore: bool) -> None:
        try:
            recovery = RecoveryService(self._controller.settings)
            if restore:
                safety_backup = recovery.restore_backup(path)
                message = "Backup restored. Start the application and sign in again."
                if safety_backup is not None:
                    message += f"\n\nPrevious data recovery copy:\n{safety_backup}"
            else:
                saved_path = recovery.create_backup(path)
                message = (
                    f"Backup saved:\n{saved_path}\n\n"
                    "Keep a copy on another device or in secure off-host storage."
                )
            self._recovery_results.put((True, message))
        except Exception as error:
            logging.getLogger(__name__).exception("Desktop recovery failed")
            self._recovery_results.put((False, str(error)))

    def _finish_recovery(self) -> None:
        try:
            succeeded, message = self._recovery_results.get_nowait()
        except queue.Empty:
            return
        self._recovering = False
        if succeeded:
            messagebox.showinfo("Recovery completed", message, parent=self._window)
        else:
            messagebox.showerror("Recovery failed", message, parent=self._window)

    def _refresh(self) -> None:
        self._finish_recovery()
        status = self._controller.status
        if self._closing and not self._recovering and self._controller.wait_stopped(timeout=0):
            self._window.destroy()
            return
        active = status.state in {ServerState.STARTING, ServerState.RUNNING, ServerState.STOPPING}
        self._status.set(
            self._recovery_message
            if self._recovering
            else (
                (status.error or "Unable to start")
                if status.state == ServerState.FAILED
                else status.state.title()
            )
        )
        self._local_address.set(status.local_url or "Start the application to open your schedule.")
        self._phone_addresses.set(
            " | ".join(status.phone_urls)
            if status.phone_urls
            else (
                "No LAN address found. Check the computer's network."
                if status.state == ServerState.RUNNING and status.bound_host == "0.0.0.0"
                else "Phone access is off."
            )
        )
        blocked = active or self._closing or self._recovering
        self._start_button.configure(state="disabled" if blocked else "normal")
        self._backup_button.configure(state="disabled" if blocked else "normal")
        self._restore_button.configure(state="disabled" if blocked else "normal")
        if self._installation_button is not None:
            self._installation_button.configure(state="disabled" if blocked else "normal")
        self._open_button.configure(
            state="normal"
            if status.state == ServerState.RUNNING and not self._closing
            else "disabled"
        )
        self._stop_button.configure(
            state="normal"
            if status.state in {ServerState.STARTING, ServerState.RUNNING}
            else "disabled"
        )
        self._lan_checkbox.configure(state="disabled" if blocked else "normal")
        self._window.after(100, self._refresh)
