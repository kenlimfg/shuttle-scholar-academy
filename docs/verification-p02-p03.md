# P02–P03 implementation and review status

Recorded 28 November 2026. These tasks are **not yet accepted**. This checkpoint preserves the implementation at the user's request while the runtime and platform checks below remain pending. P01's existing results are recorded separately in [its verification record](verification-p01.md).

## Implemented source

- **P02:** SQLite/Alembic persistence, business ownership, isolated sample/live databases, host-only first-owner setup, Argon2 passwords, persistent sessions, sign-in/out, owner-managed accounts, CSRF/origin checks, and authenticated business-scoped lessons. Frontend account forms and browser journeys are included.
- **P03:** a Tk launcher with explicit LAN access, owned server start/stop, per-directory locking, native PyInstaller configuration, and a frozen-package smoke check. The manual CI workflow defines separate Windows and macOS builds. No native package has been built yet.

## Checks performed

- Backend Ruff lint/format and strict mypy passed after the CSRF fix.
- Frontend application and test TypeScript checks passed with `--noEmit`.
- Playwright configuration and browser-test TypeScript checks passed.
- Desktop Ruff lint/format and strict mypy passed, including backend source types.
- Runtime verification is pending. Frontend test execution was declined before running. Backend pytest outside the sandbox was also declined; the sandbox attempt failed on temporary-directory permissions (eight domain tests passed, while 37 fixture errors prevented integration verification). This is not a successful backend test run.
- The new authentication/persistence tests, 23 frontend tests, browser account flows, desktop lifecycle tests, production build, and frozen-package smoke must still run. No remote CI result is claimed.
- Physical-phone access, both macOS architectures, native GUI behavior, signing, installation, and uninstall remain unverified. Later P12/P13 acceptance also covers recovery and full platform lifecycle.

## Review comments and dispositions

| Kind | Finding | Change and status |
| --- | --- | --- |
| Behavior defect | Non-ASCII CSRF header values could raise `TypeError` in the constant-time comparison and return 500. | Reject non-ASCII tokens before comparison; added a bytes-header regression test. Lint/type checks pass; runtime test pending. |
| Verification defect | The frozen smoke used an `example.invalid` account address, rejected by the backend email validator. | Changed the fictional address to `desktop-smoke@example.com`. Frozen smoke pending. |
| Verification defect | CI retries reused a coach email after a partially successful test and assumed owner setup had never completed. | Include the retry number in fictional coach emails; setup checks initialization status and signs in when a previous attempt already created the owner. Browser execution pending. |
| Build integration | Documented packaging commands lacked an installable PyInstaller dependency. | Added the pinned `packaging` extra and install command. Dependency installation/build pending. |
| Usability | Phone addresses are discovered at startup and become stale after a network change. | Launcher and documentation explicitly instruct stop/start after changing networks. Manual network-change verification pending. |
| Static check | The desktop test's repeated mutable status property assertions led mypy to retain an outdated narrowed tuple type. | Assert against named snapshots before and after restart; strict mypy passes. This was a test typing issue, not a demonstrated application defect. |

The desktop source review found no additional concrete defects in socket ownership, directory-lock release, shutdown design, or bundle resource paths. Static inspection does not establish frozen dependency collection or platform behavior. The three session review comments were resolved after confirming their fixes and rerunning the relevant static checks. Review subsequent runtime fixes before committing them.

## Resume

With execution approval, run the combined application verification, then install packaging dependencies and run desktop tests, a native Windows build, and the frozen smoke. Address failures before updating task completion. macOS and physical-phone acceptance stay open until performed on those devices. P04 implementation follows the verified persistence foundation.
