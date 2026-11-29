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

The [native packaging workflow](../.github/workflows/desktop.yml) runs for pull requests that change application or packaging inputs and can also be triggered manually. It defines Windows x64, macOS ARM64, and macOS x64 builds. Downloadable archives are available only after each platform's build and smoke check pass. See the [verification record](../docs/verification-p02-p03.md) for completed checks and remaining manual acceptance.

The launcher provides Start, Open application, Stop, status, the data directory, **Save backup**, **Restore backup**, and **Manage installation**. Stop the application before backup or restore. Save a new `.ssbackup` file outside the data directory and bundle, and retain a protected off-host copy. Restore requires confirmation, validates the selected data mode, preserves a recovery copy, and signs out restored sessions. See the [backup, restore, and upgrade procedure](../docs/backup-and-recovery.md), including command-line recovery controls.

Use **Manage installation** from a separate extracted bundle to install a copy for the current user, upgrade it explicitly, or uninstall it with a **Keep saved data** / **Delete saved data** choice. The installation records the external data directory for later launches. Close the installed launcher before upgrade or removal, even when its server is stopped. This is an application-managed bundle installation; it creates no native installer registration, startup item, shortcut, or firewall rule. Follow the [platform lifecycle procedure](../docs/platform-lifecycle.md) for exact steps and command-line options.

Phone access is off by default. To enable it, stop the server, select **Allow phones on this trusted network**, and start again. Set up the initial account using Open application on the computer; phones can then sign in using a displayed LAN address. The computer must stay awake and running. Displaying an address does not verify firewall or Wi-Fi reachability. Stop and start again after changing networks to refresh the phone address.

The local pilot uses HTTP and sample data. The launcher does not change the firewall or install startup integration. Closing the launcher stops its server.

If several phone addresses appear, use the address assigned to the host's Wi-Fi or physical LAN connection. Tunnel and virtual-machine interfaces can also supply addresses that a phone on the physical network cannot reach. An address prefix alone does not identify the correct interface.

## Frozen-package check

```text
python -m desktop.smoke desktop/dist/ShuttleScholar/ShuttleScholar.exe
```

On macOS, pass `desktop/dist/ShuttleScholar.app` instead. The check launches the frozen application from an unrelated temporary directory with a system-only PATH and cleared Python environment overrides. It sets an empty timezone search path to exercise the bundled timezone data. Checks cover frontend assets, account setup, authenticated access, CSRF, monthly draft generation in Singapore time, resource proposals/confirmations and rate overrides, attendance, a linked move into an excluded date, an explicit free trial, charge generation, partial receipts, settlement and payment retries, paid-absence approval and reversal, expense creation retries, financial reports, persistence after restart, and shutdown. Its temporary account and database are discarded afterward. The [P09/P10 verification](../docs/verification-p09-p10.md) records the fresh Windows check of the expanded workflow.

For automated control, the executable accepts:

```text
ShuttleScholar --headless --port 0 --data-dir <external-directory> --status-file <new-status.json> --stop-file <new-stop-file>
```

The status file reports readiness and the selected address. Create the specified stop file to request graceful shutdown. Use new control-file paths for each run. No desktop window opens in this mode.

The P12 smoke also refuses backup while the server runs, exports the stopped dataset, changes records, restores the export through the frozen executable, and verifies saved workflows plus session revocation. Native CI runs the backup/restore and failed-migration tests on each platform. See [P12 verification](../docs/verification-p12.md) for recorded results.

The P13 lifecycle smoke extends package coverage to managed installation, relaunch, explicit upgrade, and uninstall with both data choices. See [P13 verification](../docs/verification-p13.md) for executed results and the remaining acceptance matrix. Automated checks do not establish clean-machine GUI operation, physical-phone access, or signing/notarization. Record those separately when performed. When archiving macOS bundles, preserve their symbolic links.

```text
python -m desktop.lifecycle_smoke desktop/dist/ShuttleScholar/ShuttleScholar.exe --evidence-file desktop/dist/lifecycle-evidence.json
```

On macOS, pass the `.app` bundle instead. The evidence records platform, architecture, executed checks, and the unverified manual/signing boundaries. Upgrade smoke replaces the installation with the current bundle; historical database schema upgrades are covered separately by recovery tests.

## Manual acceptance

1. Extract the complete bundle outside the source checkout. Follow the [installation procedure](../docs/platform-lifecycle.md#install-and-first-launch), then open the installed `ShuttleScholar.exe` on Windows or `ShuttleScholar.app` on macOS. Confirm the launcher opens with phone access off.
2. Select Start, then Open application. Create a fictional owner account, select December 2026 in Schedule, and confirm the sample lesson appears. Stop and restart; sign in again, select that month, and confirm the same lesson remains.
3. While running, try starting a second copy against the same data directory. It must report that another copy is using the directory.
4. Stop, enable phone access, then start. On a real phone connected to the same trusted network, open the displayed phone address and sign in with the same account. Record the phone/browser and host OS used.
5. Close the launcher and confirm both host and phone can no longer reload the application. Reopen and confirm stored records remain.
6. From a separate bundle, complete the upgrade and both uninstall choices in the [P13 acceptance matrix](../docs/verification-p13.md#manual-acceptance-record). Use disposable fictional records for deletion checks and retain an external export.

These are sample-data checks. Keep unknown platform results pending rather than inferring them from another operating system or an emulated phone viewport.

PyInstaller is pinned to [6.22.3](https://pyinstaller.org/en/stable/CHANGES.html); its [manual](https://pyinstaller.org/en/stable/) describes platform-specific builds. Pilot archives are unsigned. Windows trust prompts and macOS Gatekeeper restrictions remain distribution limitations; manual lifecycle acceptance is tracked under P13.
