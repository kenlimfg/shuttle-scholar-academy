# Backup, restore, and upgrade

Backup and restore run on the host computer through the desktop launcher. They cover the selected **Sample** or **Live** dataset, including accounts, students, lessons, attendance, charges, receipts, credits, and expenses. They do not move records between modes. Stop the application first; other launchers and development servers using the same data directory must also be stopped.

## Save a backup

1. In the launcher, select **Stop** and wait for **Stopped**.
2. Select **Save backup** and choose a new `.ssbackup` file outside the displayed data directory and installed application.
3. Keep a copy on removable storage or another protected off-host destination. A second file on the host's disk cannot protect against losing that computer. Keep more than one dated backup and periodically rehearse restoration into a separate data directory.

The export is a consistent SQLite snapshot with a format/version manifest and checksum. An existing export is never overwritten. This version accepts databases up to 512 MiB. Backups include password hashes and private business records; store them with access restricted to the people responsible for recovery. The archive is not encrypted. Its checksum detects accidental damage, not malicious changes; restore only trusted backups.

## Restore a backup

1. Check the mode displayed in the launcher and stop the application. The window shows the selected mode; it does not switch modes. To open it in a particular mode, run `ShuttleScholar --data-mode sample` or `ShuttleScholar --data-mode live`. Installed copies use their recorded data directory; open a separate extracted bundle with `--data-dir <data-directory>` to restore into another directory. `SHUTTLE_DATA_MODE` also sets the default.
2. Select **Restore backup**, choose a trusted `.ssbackup` file, and confirm replacing the selected dataset.
3. Wait for completion. The launcher reports the recovery copy retained for the records being replaced, when a current database exists.
4. Start the application and sign in with an account from the backup. Check the expected students, calendar, receipts, balances, and figures before continuing work.

Restoration validates the archive, checksum, database integrity, supported schema, and data mode. It upgrades a staged copy before replacing the current database. A validation or migration failure leaves current records in place. Sample backups cannot restore into Live mode or vice versa. A backup from an unsupported newer schema requires the matching or newer application.

All saved browser sessions in the restored copy are revoked. Passwords and account roles come from the backup. Restoration rolls the entire selected dataset back to the saved point, including financial changes made afterward; it does not merge records. The other data mode and the source export remain separate.

Automatic pre-restore and pre-upgrade archives are retained under `recovery` in the data directory. If the current database is damaged and cannot produce a valid archive, restoration preserves its original database and journal files in a clearly labeled raw recovery directory instead. That directory retains evidence for manual recovery; it is not a valid `.ssbackup` export. Restoration stops if it cannot safely preserve existing files.

These local recovery copies are useful for undoing an operation, but are not off-host backups. Review and copy them to protected external storage before removing any old recovery copies.

## Upgrade and recover from a failed migration

1. Save an external backup and stop the old application. Keep the old application package available.
2. For a managed installation, open a separate new bundle and use **Manage installation** then **Upgrade…**, following the [platform lifecycle procedure](platform-lifecycle.md#upgrade-an-installation). Close the installed launcher first. Keep the data directory outside the program and use the same data directory and mode. For an extracted portable bundle, retain the complete replacement bundle together and select that same external data directory.
3. Start the new application. Before an existing schema changes, it creates a pre-upgrade recovery archive. If this copy cannot be saved, the upgrade stops. Starting an already current database does not create redundant copies.
4. Sign in and check the saved records. Database migrations preserve existing data and financial snapshots.

If migration fails, startup stops and its transaction rolls back the schema and data changes. Do not delete the database or set up a replacement account. Preserve the data directory, recovery archives, and error details. Correct the underlying problem and retry the upgrade, or return to the previous compatible application after verifying that the database remains at its original revision. An older package must not be used against a successfully upgraded schema it does not support.

If explicit recovery is needed, stop all copies and restore the retained pre-upgrade archive with a compatible package. Restoration itself upgrades a staged copy, so an application with the same unresolved migration error will refuse it without replacing current records. Retain the original backup until recovery and financial checks are complete.

## Command-line operation

The packaged executable supports the same stopped-server operations:

```text
ShuttleScholar --data-dir <data-directory> --data-mode sample --backup <external-file.ssbackup> --result-file <new-result.json>
ShuttleScholar --data-dir <data-directory> --data-mode sample --restore <backup.ssbackup> --confirm-restore --result-file <new-result.json>
```

Use the executable inside the macOS application bundle when running from a terminal. In development, replace `ShuttleScholar` with `python -m desktop.launcher` using the project environment. Result files are optional and must use new paths in an existing parent directory outside the data and application directories. They provide results for the Windows windowed executable without relying on console output. Exit code 0 means success; 1 means an operation failed. An existing or invalid result destination is preserved and may yield no JSON, so automated callers must check the exit code and result file. Recovery commands do not start a server and cannot be combined with headless server controls.

## Verification boundaries

The [P12 verification record](verification-p12.md) distinguishes automated recovery and package checks from manual platform acceptance. A test using a temporary external directory demonstrates separation and restoration, but does not establish that the coach has stored a backup off the host. Choose and rehearse that destination before live use. Managed installation, upgrade, and explicit uninstall data choices are described in the [lifecycle procedure](platform-lifecycle.md); [P13 verification](verification-p13.md) tracks current checks, signing limitations, and pending manual platform acceptance.
