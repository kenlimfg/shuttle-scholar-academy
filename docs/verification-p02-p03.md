# P02–P03 implementation and review status

Updated 28 November 2026. **P02 and P03 implementation are complete.** Native Windows and macOS automated packaging checks passed, and the user confirmed the Windows launcher and physical-phone checks. Manual macOS acceptance remains open while development proceeds under the implementation plan's platform exception. P01's results are recorded separately in [its verification record](verification-p01.md).

## Implemented source

- **P02:** SQLite/Alembic persistence, business ownership, isolated sample/live databases, host-only first-owner setup, Argon2 passwords, persistent sessions, sign-in/out, owner-managed accounts, CSRF/origin checks, and authenticated business-scoped lessons. Frontend account forms and browser journeys are included.
- **P03:** a Tk launcher with explicit LAN access, owned server start/stop, per-directory locking, native PyInstaller configuration, and a frozen-package smoke check. The native CI workflow now runs on relevant pull requests as well as manual dispatch, with separate Windows and macOS builds.

## Checks performed

- Verified on Windows with Python 3.14.6, Node 24.15.0, Angular 22.3.0, and Playwright using installed Microsoft Edge (`PLAYWRIGHT_CHANNEL=msedge`). All test data was fictional and isolated from the default application-data directory.
- Backend Ruff lint/format and strict mypy passed. **46 backend tests passed**, including account/session persistence after application recreation, migration reruns, concurrent first-owner setup, unauthenticated access, role permissions, CSRF/origin rejection, and business/sample/live isolation.
- **23 frontend tests passed**, covering account forms, session restoration/expiry, HTTP behavior, and schedule states. The production Angular build passed.
- Prettier and Playwright/tool TypeScript checks passed. **13 browser tests passed**: initial owner setup plus desktop/mobile account and schedule flows, including owner-created coach permissions, sign-out, valid production assets, Singapore lesson times, and error/empty states.
- The first `npm run verify` reached the browser stage after passing all earlier checks, then exposed two cache-related test setup failures. After the focused fixture fix below, formatting/type checks and the full `npm run test:e2e` suite passed. No application source changed after its successful unit tests/build; total passing tests across these checks: **82**.
- P02's [GitHub Actions run](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46129315639) also passed all 82 tests and the production build on Ubuntu with bundled Chromium.
- Backend tests emit a non-blocking Starlette deprecation warning about its HTTPX test-client integration; the 46 tests passed with the pinned dependencies.
- Windows launcher and physical-phone access are confirmed by the user's manual check below. Manual macOS GUI behavior, release signing, installation, and uninstall remain unverified. Later P12/P13 acceptance also covers recovery and full platform lifecycle.

## P03 native packaging checks

- Windows 11 x64, Python 3.14.6, PyInstaller 6.22.3, and hooks 2026.10. Packaging dependencies are pinned in the project constraints, including platform-specific dependencies.
- All **15 desktop tests passed**, covering lifecycle ownership, duplicate directory locks, startup failures, explicit LAN exposure, and smoke-check shutdown failures. Ruff lint/format and strict mypy passed; `pip check` found no incompatible installed requirements.
- The Angular production build and native Windows one-folder build passed. A ZIP containing the complete application folder was extracted into a separate workspace directory and passed the same frozen smoke check. It contains no application database or account credentials.
- The frozen executable passed the package smoke check from an unrelated temporary directory with Python/Node excluded from PATH and Python/environment overrides removed. Checks covered bundled HTML/JavaScript, migrations, first-owner setup, authenticated lessons, CSRF, logout, changed-data persistence after restart, rejection of repeated first-owner setup, and closed listeners after shutdown. Duplicate process locking passed separately in the desktop tests. The host still has development tools installed; this is not a clean-machine GUI test.
- The first smoke run completed its application checks but failed Windows temporary-directory cleanup because its own SQLite connection remained open. Explicit connection closure fixed that failure; the subsequent run passed including cleanup.
- The [native CI run](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46130952398) passed on Windows x64, macOS ARM64, and macOS x64 at commit `3b527b8`. Each platform passed 15 desktop tests, lint/type checks, the Angular/native build, and its frozen-package smoke. All three archives were uploaded to that run. The [application CI run](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46130952408) also passed.
- The user reported that the requested Windows/phone manual checks worked: launch, initial account setup, restart persistence, duplicate-server rejection, phone sign-in, and shutdown. Phone access succeeded through the host's Wi-Fi address (`192.xxx`); the displayed `172.xxx` addresses were not reachable from the phone. Local interface inspection identified separate tunnel/virtual interfaces for those addresses. This does not indicate a failed Wi-Fi/LAN connection.
- Manual macOS launcher/device acceptance is still open; automated macOS package checks are not a substitute for it. The [manual procedure](../desktop/README.md#manual-acceptance) remains the acceptance checklist. The plan permits other development while outstanding macOS checks remain explicitly recorded; milestone platform acceptance and P13 are not marked complete.

## Review comments and dispositions

| Kind | Finding | Change and status |
| --- | --- | --- |
| Behavior defect | Non-ASCII CSRF header values could raise `TypeError` in the constant-time comparison and return 500. | Reject non-ASCII tokens before comparison; the bytes-header regression passed as part of the 46 backend tests. |
| Verification defect | The frozen smoke used an `example.invalid` account address, rejected by the backend email validator. | Changed the fictional address to `desktop-smoke@example.com`; the Windows frozen smoke passed. |
| Verification defect | CI retries reused a coach email after a partially successful test and assumed owner setup had never completed. | Include the retry number in fictional coach emails; setup can sign in when an earlier attempt created the owner. Normal browser flows passed; an intentionally interrupted CI retry was not simulated. |
| Verification defect, reproduced | Schedule tests signed in through the UI before checking production assets, warming the cache and producing valid HTTP 304 responses where the cold-load assertions expected 200. | Authenticate through the shared API cookie session before the first browser navigation. Preserve the 200/MIME assertions and separate UI sign-in tests. Both affected tests and all 13 browser tests passed. |
| Build integration | Documented packaging commands lacked an installable PyInstaller dependency. | Added pinned packaging dependencies and install instructions. Windows and both macOS CI installation/build jobs passed. |
| Verification defect | The frozen smoke could overlook a process that had already crashed before shutdown cleanup began. | Always inspect its exit status and reject unsolicited exits after readiness. Five regression cases and the full 15-test desktop suite passed. |
| Verification defect, reproduced | The smoke check's SQLite context committed changes without closing its connection, blocking temporary-file cleanup on Windows. | Explicitly close the connection after committing the fixture edit. The frozen smoke now passes including cleanup. |
| Static portability defect, reproduced in macOS CI | The smoke launcher referenced Windows-only `CREATE_NO_WINDOW` inside a conditional expression that mypy still checked on macOS. | Use an explicit platform-guarded statement before launching. Windows/macOS type checks and the native CI rerun passed. |
| Usability | Phone addresses are discovered at startup and become stale after a network change. | Launcher and documentation explicitly instruct stop/start after changing networks. Manual network-change verification pending. |
| Static check | The desktop test's repeated mutable status property assertions led mypy to retain an outdated narrowed tuple type. | Assert against named snapshots before and after restart; strict mypy passes. This was a test typing issue, not a demonstrated application defect. |

The desktop source review found no additional concrete defects in socket ownership, directory-lock release, shutdown design, or bundle resource paths. Static inspection does not establish frozen dependency collection or platform behavior. The three session review comments were resolved after confirming their fixes and rerunning the relevant static checks. Review subsequent runtime fixes before committing them.

## Resume

Continue with P04 student/resource management. Keep manual macOS and full P12/P13 lifecycle checks open, and perform them before claiming complete platform acceptance or starting a live pilot.
