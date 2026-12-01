# Platform installation and removal

The downloaded Windows or macOS bundle includes the runtime, backend, and browser application. Installation copies it into a dedicated directory for the current user and records its external data directory. Python, Node, Docker, and administrator access are not part of the coach's setup.

This is an application-managed bundle installation. It does not register an MSI/pkg installer, add a Start menu shortcut, create a login item, or change firewall rules. Open the installed executable or application bundle directly. Closing the launcher stops its server; it does not leave a background service running.

## Install and first launch

1. Download the archive for the host's operating system and processor: Windows x64, macOS ARM64 (Apple Silicon), or macOS x64 (Intel). Extract the complete archive into a separate directory. Keep macOS bundle symbolic links intact.
2. Open `ShuttleScholar.exe` on Windows or `ShuttleScholar.app` on macOS from the extracted bundle. Leave its server stopped. The launcher shows the data directory it will use; this directory must stay outside both the downloaded bundle and installed application. To choose another directory before installation, launch this downloaded copy with `--data-dir <external-data-directory>`.
3. Select **Manage installation**, then **Install…**. Choose a parent directory that belongs to this user. Installation creates a dedicated `ShuttleScholarApplication` child; it must not replace an unrelated directory. Confirm the displayed installation and data locations.
4. After installation completes, close the downloaded launcher and open the installed executable or application bundle at the reported location. The launcher shows **Installed** and its installation folder instead of **Manage installation**. A normal launch uses the recorded data directory. The Sample and Live datasets remain separate; installation does not copy or combine them.
5. Select **Start**, then **Open application**. Create the first owner account on the host computer, using fictional details for this sample pilot. Stop, close, and reopen the installed application; confirm that the same account and records remain.

Keep a complete downloaded bundle available for future upgrade or removal. **Manage installation** is available only in a separate extracted bundle; the installed launcher displays guidance to close it and use that bundle. These operations run from a separate bundle because a running installed application cannot safely replace or remove itself. Close every launcher using the installation before managing it, even if its server is stopped. A launcher run from development source has no installation controls.

Existing installations in a `ShuttleScholarInstallation` folder still work. Select that existing folder when upgrading or uninstalling; the new name applies to fresh GUI installations. Do not rename or move an existing installation folder manually, because its manifest records the installation path.

Keep the dedicated installation unchanged. Its `installation.json` records the external data directory and inventory of installed files; upgrade and removal verify the inventory before changing it. Put exports and personal files elsewhere. A sibling lock directory coordinates installed launchers and management. An installed copy requires its recorded data directory; use a separate extracted copy for recovery into another directory.

## Phone access and shutdown

Phone access starts disabled. Stop the server, select **Allow phones on this trusted network**, then start it and open the displayed phone address on a phone connected to the same trusted network. Complete first-owner setup on the host before signing in on a phone. If several addresses appear, use the computer's physical Wi-Fi/LAN address; tunnel and virtual-machine addresses may be unreachable.

The host must remain awake and running. A displayed address does not establish Wi-Fi or firewall reachability. If Windows requests network permission, allow access only on the intended trusted private network. Where a host needs a manually configured firewall rule, restrict it to this application and network; never disable the firewall. Installation does not create or remove these user-managed rules.

The sample pilot uses HTTP. It is not approved for real student records until the live-data access and transport arrangements are validated. After changing networks, stop and restart to refresh the displayed addresses. **Stop** or closing the launcher releases the server; confirm that host and phone can no longer reload the application.

## Upgrade an installation

1. Use **Save backup** to export the selected dataset to a new external `.ssbackup` file. Keep a protected off-host copy and retain the old downloaded package. Export Sample and Live separately if both contain records. See [backup and recovery](backup-and-recovery.md).
2. Stop the server and close all launchers using the installed application. Extract the new matching platform/processor bundle separately and open its launcher. Leave its server stopped.
3. Select **Manage installation**, then **Upgrade…**, and choose the existing installation directory. The window reads its recorded data directory automatically. Confirm the displayed locations. Upgrading requires the application's installation record and retains its recorded data directory.
4. Close the downloaded launcher, open the upgraded installed application, and start it. Sign in and check students, schedule, receipts, balances, and figures.

Replacing the program and upgrading the database are separate steps. Startup creates a recovery archive before changing an existing database schema. A failed migration stops startup and rolls back its transaction. Preserve the data, recovery archive, and error details, then follow the [failed-migration procedure](backup-and-recovery.md#upgrade-and-recover-from-a-failed-migration). A previous package must not be used against a successfully upgraded schema it does not support.

Program replacement stages a complete sibling copy before switching it into place and restores the previous bundle if that switch fails. If cleanup fails after successful replacement, an old `.<installation-name>.previous-*` sibling may remain; retain the reported details when investigating it. That old program copy is separate from database recovery archives.

## Uninstall with an explicit data choice

1. Save any needed backups outside the installation and data directories, preferably on protected off-host storage.
2. Stop the server and close all launchers using the installation. Open a separate extracted bundle, leaving its server stopped.
3. Select **Manage installation**, then **Uninstall…**, and choose the installed directory. The window reads its recorded data directory automatically. Select **Keep saved data** or **Delete saved data** explicitly. Cancel leaves the installation in place.
4. Review the exact installation and data locations before selecting **Uninstall**. Deleting data requires an additional final confirmation. Removal affects the managed installation. The separate downloaded bundle remains available.

**Keep saved data** retains the external records for a later installation using that same directory. **Delete saved data** removes the application's saved Sample and Live records and local recovery copies from its recorded data directory; it is not limited to the mode displayed in the launcher. External exports remain separate. Review the deletion choice carefully: a local recovery copy is lost along with the data it protects.

Deletion recognizes the two application databases and their SQLite sidecars, desktop logs, and the application's named recovery archives or damaged-database snapshots. Unknown contents cause refusal before removal. Move personal files and exports elsewhere, then review the operation again; do not remove unknown files merely to bypass the check. The data directory retains its `desktop.lock` coordination file after deletion, and the sibling installation-lock directory can remain. These lock files contain no saved business records.

The installer creates no startup or firewall integration, so it has none to remove. Any shortcuts or network permissions created manually by the user remain user-managed.

File ownership checks run before removal. An unexpected disk or permission error during deletion can leave a partially removed installation or dataset; deletion is not transactional. Retain the error details and external backup, correct the underlying access problem, and inspect what remains before retrying.

## Command-line management

Run these commands from the separate downloaded bundle, with the installed launcher closed:

```text
ShuttleScholar --install <new-installation-directory> --data-dir <external-data-directory> --result-file <new-result.json>
ShuttleScholar --install <existing-installation-directory> --upgrade --data-dir <recorded-data-directory> --result-file <new-result.json>
ShuttleScholar --uninstall <installation-directory> --data-retention keep --data-dir <recorded-data-directory> --result-file <new-result.json>
ShuttleScholar --uninstall <installation-directory> --data-retention delete --data-dir <recorded-data-directory> --result-file <new-result.json>
```

On Windows, run `ShuttleScholar.exe`; on macOS, use `ShuttleScholar.app/Contents/MacOS/ShuttleScholar`. Management requires a packaged executable and never starts a server. The install target is the dedicated installation directory itself; unlike the window's Install action, the command does not append a child name.

Use a new result filename in an existing parent directory outside the data directory, source bundle, and installation. Exit code 0 indicates success; 1 indicates failure. An invalid or existing result destination may yield no JSON, so automation must check both exit status and the result file. The explicit `delete` argument authorizes the same data removal as the window's final confirmation.

## Signing and platform acceptance

Current archives are unsigned pilot builds. Windows may show an unknown-publisher or SmartScreen warning; macOS Gatekeeper may block an unsigned, unnotarized download. Distribution trust has not been established. Do not disable OS security controls to make a build run; signing, notarization, and a trusted distribution process remain release work.

The native workflow targets Windows x64, macOS ARM64, and macOS x64 independently. Automated package checks exercise isolated fictional records; they do not establish clean-machine graphical operation or physical-phone access. Record each host OS/version, processor, package revision, and phone/browser result separately using [P13 verification](verification-p13.md). The Windows launcher/phone confirmation recorded for P03 is earlier evidence and does not substitute for a fresh installed P13 check.
