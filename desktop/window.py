import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from desktop.server import DesktopServer, ServerState


class LauncherWindow:
    def __init__(self, controller: DesktopServer, allow_lan: bool = False) -> None:
        self._controller = controller
        self._closing = False
        self._window = tk.Tk()
        self._window.title("Shuttle Scholar")
        self._window.minsize(520, 360)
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

    def _start(self) -> None:
        try:
            self._controller.start(allow_lan=self._allow_lan.get())
        except Exception as error:
            messagebox.showerror("Unable to start", str(error), parent=self._window)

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

    def _refresh(self) -> None:
        status = self._controller.status
        if self._closing and self._controller.wait_stopped(timeout=0):
            self._window.destroy()
            return
        active = status.state in {ServerState.STARTING, ServerState.RUNNING, ServerState.STOPPING}
        self._status.set(
            (status.error or "Unable to start")
            if status.state == ServerState.FAILED
            else status.state.title()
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
        self._start_button.configure(state="disabled" if active or self._closing else "normal")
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
        self._lan_checkbox.configure(state="disabled" if active or self._closing else "normal")
        self._window.after(100, self._refresh)
