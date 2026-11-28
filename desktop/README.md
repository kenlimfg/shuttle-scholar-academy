# Desktop launcher

This native bundle contains the Python runtime, backend, database migrations, and compiled Angular application. The installed application does not require Python, Node, or Docker. Data stays in the backend's per-user data directory, outside the replaceable bundle.

## Development and packaging

Use the project environment and build the frontend first:

```text
npm run build
python -m pip install -c backend/requirements.lock -e "backend[dev,packaging]"
python -m desktop.launcher
python -m pytest desktop/tests
python -m desktop.build
```

Run Python commands with the project's activated virtual environment. Packaging requires the project's PyInstaller dependency and a Python installation with Tcl/Tk. Build on the target operating system and architecture. Output is under `desktop/dist`: a `ShuttleScholar` directory on Windows and a `ShuttleScholar.app` bundle on macOS. Keep the entire output application together.

The manually triggered [native packaging workflow](../.github/workflows/desktop.yml) defines Windows x64, macOS ARM64, and macOS x64 builds. Its checks and downloadable archives are available only after a successful run; the workflow has not yet been executed for P03.

The launcher provides Start, Open application, Stop, and status. Phone access is off by default. To enable it, stop the server, select **Allow phones on this trusted network**, and start again. Set up the initial account using Open application on the computer; phones can then sign in using a displayed LAN address. The computer must stay awake and running. Displaying an address does not verify firewall or Wi-Fi reachability. Stop and start again after changing networks to refresh the phone address.

The local pilot uses HTTP and sample data. The launcher does not change the firewall or install startup integration. Closing the launcher stops its server.

## Frozen-package check

```text
python -m desktop.smoke desktop/dist/ShuttleScholar/ShuttleScholar.exe
```

On macOS, pass `desktop/dist/ShuttleScholar.app` instead. The check launches the frozen application from an unrelated temporary directory with Python-related environment variables removed and a system-only PATH. It verifies bundled frontend assets, account setup, authenticated access, CSRF, persistence after restart, and shutdown. Its temporary account and database are discarded afterward.

For automated control, the executable accepts:

```text
ShuttleScholar --headless --port 0 --data-dir <external-directory> --status-file <new-status.json> --stop-file <new-stop-file>
```

The status file reports readiness and the selected address. Create the specified stop file to request graceful shutdown. Use new control-file paths for each run. No desktop window opens in this mode.

These checks do not establish manual macOS GUI operation, physical-phone access, signing/notarization, or installer/uninstaller behavior. Record those separately when performed. When archiving macOS bundles, preserve their symbolic links.

PyInstaller is pinned to [6.22.3](https://pyinstaller.org/en/stable/CHANGES.html); its [manual](https://pyinstaller.org/en/stable/) describes platform-specific builds. This bundle is intended for the P03 proof of packaged operation; installer and uninstall behavior are tracked under P13.
