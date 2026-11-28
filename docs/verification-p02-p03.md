# P02–P03 implementation and review status

Updated 28 November 2026. **P02 is complete; P03 remains unverified.** The previously merged checkpoint preserved source while runtime checks were pending. The P02 verification below now supersedes those earlier execution limits. P01's results are recorded separately in [its verification record](verification-p01.md).

## Implemented source

- **P02:** SQLite/Alembic persistence, business ownership, isolated sample/live databases, host-only first-owner setup, Argon2 passwords, persistent sessions, sign-in/out, owner-managed accounts, CSRF/origin checks, and authenticated business-scoped lessons. Frontend account forms and browser journeys are included.
- **P03:** a Tk launcher with explicit LAN access, owned server start/stop, per-directory locking, native PyInstaller configuration, and a frozen-package smoke check. The manual CI workflow defines separate Windows and macOS builds. No native package has been built yet.

## Checks performed

- Verified on Windows with Python 3.14.6, Node 24.15.0, Angular 22.3.0, and Playwright using installed Microsoft Edge (`PLAYWRIGHT_CHANNEL=msedge`). All test data was fictional and isolated from the default application-data directory.
- Backend Ruff lint/format and strict mypy passed. **46 backend tests passed**, including account/session persistence after application recreation, migration reruns, concurrent first-owner setup, unauthenticated access, role permissions, CSRF/origin rejection, and business/sample/live isolation.
- **23 frontend tests passed**, covering account forms, session restoration/expiry, HTTP behavior, and schedule states. The production Angular build passed.
- Prettier and Playwright/tool TypeScript checks passed. **13 browser tests passed**: initial owner setup plus desktop/mobile account and schedule flows, including owner-created coach permissions, sign-out, valid production assets, Singapore lesson times, and error/empty states.
- The first `npm run verify` reached the browser stage after passing all earlier checks, then exposed two cache-related test setup failures. After the focused fixture fix below, formatting/type checks and the full `npm run test:e2e` suite passed. No application source changed after its successful unit tests/build; total passing tests across these checks: **82**.
- Desktop source Ruff lint/format and strict mypy passed during the earlier checkpoint review. Desktop lifecycle tests, native package builds, and the frozen-package smoke remain pending under P03. No remote CI result is claimed.
- Backend tests emit a non-blocking Starlette deprecation warning about its HTTPX test-client integration; the 46 tests passed with the pinned dependencies.
- Physical-phone access, both macOS architectures, native GUI behavior, signing, installation, and uninstall remain unverified. Later P12/P13 acceptance also covers recovery and full platform lifecycle.

## Review comments and dispositions

| Kind | Finding | Change and status |
| --- | --- | --- |
| Behavior defect | Non-ASCII CSRF header values could raise `TypeError` in the constant-time comparison and return 500. | Reject non-ASCII tokens before comparison; the bytes-header regression passed as part of the 46 backend tests. |
| Verification defect | The frozen smoke used an `example.invalid` account address, rejected by the backend email validator. | Changed the fictional address to `desktop-smoke@example.com`. Frozen smoke pending. |
| Verification defect | CI retries reused a coach email after a partially successful test and assumed owner setup had never completed. | Include the retry number in fictional coach emails; setup can sign in when an earlier attempt created the owner. Normal browser flows passed; an intentionally interrupted CI retry was not simulated. |
| Verification defect, reproduced | Schedule tests signed in through the UI before checking production assets, warming the cache and producing valid HTTP 304 responses where the cold-load assertions expected 200. | Authenticate through the shared API cookie session before the first browser navigation. Preserve the 200/MIME assertions and separate UI sign-in tests. Both affected tests and all 13 browser tests passed. |
| Build integration | Documented packaging commands lacked an installable PyInstaller dependency. | Added the pinned `packaging` extra and install command. Dependency installation/build pending. |
| Usability | Phone addresses are discovered at startup and become stale after a network change. | Launcher and documentation explicitly instruct stop/start after changing networks. Manual network-change verification pending. |
| Static check | The desktop test's repeated mutable status property assertions led mypy to retain an outdated narrowed tuple type. | Assert against named snapshots before and after restart; strict mypy passes. This was a test typing issue, not a demonstrated application defect. |

The desktop source review found no additional concrete defects in socket ownership, directory-lock release, shutdown design, or bundle resource paths. Static inspection does not establish frozen dependency collection or platform behavior. The three session review comments were resolved after confirming their fixes and rerunning the relevant static checks. Review subsequent runtime fixes before committing them.

## Resume

Continue P03: install packaging dependencies, run desktop lifecycle tests, build the native Windows package, and run the frozen smoke. Verify macOS builds and physical-phone access separately. Those checks and full milestone 1 acceptance remain open; they are not implied by P02 completion.
