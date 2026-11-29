# P12 backup, restore, and upgrade verification

P12 adds stopped-server backup/restore to the desktop launcher and packaged command line, a directory lock shared with development servers, and recovery archives before schema upgrades. The [recovery procedure](backup-and-recovery.md) covers operation, retention, and failure recovery. No new schema revision is introduced.

## Completed checks

Verified on Windows on 29 November 2026 with Python 3.14.6, Node 24.15.0, and Microsoft Edge, using isolated fictional records.

- Backend Ruff lint/format and strict mypy passed. **271 backend tests passed**, including 28 recovery tests and four directory-lock tests. Coverage includes financial-record restoration, saved-session revocation, historical-schema upgrades, injected DDL/data migration failure and retry, backup-write failure, WAL snapshots and recovery, malformed archives, mode separation, structural schema validation, corrupt-current database preservation, replacement failure, and an active independent SQLite process.
- Frontend formatting and tools TypeScript checks passed. **138 frontend tests passed**, and the production build passed at **497.23 kB** initial output within the unchanged 500 kB warning budget.
- **51 browser tests passed** on desktop and 390-pixel phone layouts with four workers. An earlier eight-worker run passed 50 and timed out during sign-in in one resource test; the captured state showed the sign-in request still pending. The complete four-worker run passed without changing test assertions or application authentication.
- Desktop Ruff lint/format and strict mypy passed. **43 desktop tests passed**, covering launcher lifecycle, recovery arguments and result reporting, stopped-server controls, confirmation, worker completion, error recovery, and frozen-smoke result validation.
- A fresh Windows frozen package passed the full workflow with a system-only PATH and isolated data. It refuses backup while running, exports while stopped, restores after a recorded change, preserves a pre-restore archive, rejects saved sessions, accepts the original account credentials, and restores planning, resources, attendance, moves, charges, receipts, missed-lesson records, calendar, and financial figures. The source export remains unchanged and shutdown releases the server. The package was rebuilt and retested after the final schema-validation change.

Total: **460 application tests plus 43 desktop tests**.

The backend emitted the existing Starlette/httpx deprecation warning and expected SQLAlchemy reflection warnings from a deliberately added unsupported index. The invalid archive is rejected and current records are preserved. No required check failed in the final runs.

## Review and disposition

The review-code skill was applied during implementation and independent review, including the final staged snapshot before commit.

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Behavior defect | Comparing generated schema SQL rejected healthy databases when Alembic emitted equivalent constraints in a different order. | Fixed: compare reflected structure and explicit schema objects against trusted historical migrations. A reordered-constraint round trip passes; independent review also matched 20 separately generated schemas. An added unsupported expression index is rejected. |
| Behavior defect | A corrupt current database prevented restoration because making its validated safety archive failed. | Fixed: preserve original damaged database/journals in a separate raw recovery directory. Corrupt headers, invalid references, retained sidecars, and replacement-failure rollback are tested. Permission and ordinary I/O failures still stop restoration. |
| Behavior defect | POSIX raw-preservation locks initially used the default offset and could release when a second descriptor closed. | Fixed: lock SQLite's explicit byte range and copy through the same locked handle. Independent-process refusal passes on Windows; POSIX execution is included in native CI. |
| Behavior/reporting defect | Bundle-path refusal could occur before command-line recovery wrote its requested result. | Fixed: route recovery validation through the result handler; the refusal result and absence of unintended data are tested. |
| Behavior/reporting defect | An invalid/existing result destination could open a blocking dialog in a frozen automated command. | Fixed: explicit result-file requests return failure without a modal. Existing results and database contents are retained. |
| Author preference | Restore-only helpers lived outside their owning service. | Adopted: archive unpacking, replacement preparation, and damaged-file handling belong to `RecoveryService`; shared migration/archive utilities remain available to startup. |
| Test lifecycle mismatch | Older restart tests kept the original server alive, while concurrency tests started a second server for a second client. | Updated: persistence tests stop the original lifespan; concurrent requests use separate clients on one running app. All original business assertions remain; 139 tests in the seven affected files and the final complete backend suite pass. |
| Documentation clarity | Recovery guidance implied an in-window mode selector and omitted result-path restrictions. | Fixed: document launch flags/environment, existing parent directories, external result paths, exit codes, and possible absence of JSON on invalid destinations. |

No required behavior, readability, or coding-preference findings remain open.

## Platform and operational limits

The first macOS ARM64 CI run stopped at strict mypy because the recovery smoke command referenced Windows-only `subprocess.CREATE_NO_WINDOW` in a conditional expression. An explicit platform guard now matches the existing server-launch code. The error was reproduced locally with `--platform darwin`; the corrected code passes strict mypy for both `darwin` and `win32`, desktop Ruff checks, all 43 desktop tests, and the Windows package smoke. Native CI must still verify the updated commit on macOS.

The native packaging workflow now runs recovery and lock regressions on Windows x64, macOS ARM64, and macOS x64 before its frozen smoke. Remote CI results are separate from the local checks above and are available on the PR; this record does not claim an unobserved Mac result.

Build workers, browser processes, Python temporary fixtures, and native packaging required execution outside the Windows sandbox. Backups are unencrypted whole-dataset archives, capped at 512 MiB. Exporting to a separate temporary directory verifies separation and restoration; it does not prove that the coach has retained a copy off the host. Choose protected removable/off-host storage and rehearse recovery before live use.

Manual macOS acceptance, real-device phone checks, signing/notarization, clean installation/uninstallation, and full upgrade lifecycle acceptance remain P13/platform work. Local recovery archives alone do not protect against losing the host. Milestone 4 acceptance remains open.
