# P13 platform lifecycle verification

P13 adds an application-managed per-user installation, explicit upgrades, and uninstall with a required keep/delete data choice. A separate downloaded bundle manages the installed copy. Its record binds the installation to an external data directory; ordinary installed launches use that directory. See the [operating procedure](platform-lifecycle.md).

The implementation does not create startup tasks, login items, registry registration, shortcuts, or firewall rules. It therefore has no application-owned OS integration to remove. Native MSI/pkg installers, signed Windows releases, and Apple signing/notarization remain outside this pilot implementation.

## Current check status

Verified locally on Windows x64 on 29 November 2026 with Python 3.14.6 and Node 24.15.0, using isolated fictional records. Remote native CI and manual platform acceptance are tracked separately below.

| Check | P13 result |
| --- | --- |
| Desktop lint, formatting, and strict typing | Passed Ruff and strict mypy for both `win32` and `darwin` across 99 source files |
| Desktop lifecycle and launcher tests | 116 passed; four symbolic-link tests skipped because this Windows host cannot create symlinks |
| Backend recovery and data-lock regressions | Full backend suite: 271 passed, including recovery and lock cases; Ruff and strict mypy passed |
| Frontend checks and production build | 138 tests passed; formatting/tools checks and 497.23 kB production build passed |
| Desktop/mobile browser tests | 51 passed in Microsoft Edge with eight workers; full `npm run verify` passed |
| Windows x64 package build and lifecycle smoke | Fresh PyInstaller build, full frozen application/recovery smoke, and all 13 installation lifecycle checks passed |
| macOS ARM64 native CI | Pending current-commit CI |
| macOS x64 native CI | Pending current-commit CI |
| Clean-machine GUI and physical-phone acceptance | Pending separately for each platform |

The lifecycle smoke exercises fresh installation, installed launch with persisted account/student records, relaunch, running-copy refusal, explicit upgrade retaining data, uninstall retaining data, reinstall, unknown-file refusal, and explicit deletion with external backups preserved. It also checks LAN binding through local HTTP and closure of the listening socket after shutdown. A frozen executable check with a system-only PATH establishes bundled runtime operation; it does not prove installation on a clean machine or exercise native GUI prompts. Replacing the current bundle exercises program replacement; historical schema upgrades remain covered separately by recovery tests.

Total local tests: **576 passed, four privilege-dependent symlink cases skipped**, plus both frozen smoke checks. The Windows lifecycle evidence reports `win32`/`AMD64`, success for all 13 recorded checks, and unverified manual GUI, clean-machine, physical-phone, and signing acceptance.

Run `python -m desktop.lifecycle_smoke <executable-or-app> --evidence-file <result.json>` after building. The native workflow retains JSON evidence with the OS, processor, executed checks, and explicit false values for unverified physical-phone, native GUI, clean-machine, and signing acceptance. A configured check is not a passing result; use the status table above for observed P13 runs.

## Review and disposition

The review-code skill was applied during implementation and independent review, including the intended task files and final staged snapshot before commit.

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Behavior defect | The downloaded launcher's open log handler could block Windows deletion of the installed dataset's log. | Fixed: detach and close rotating handlers during installation management, then restore logging. A regression uses a real file handler and deletes its log successfully. |
| Behavior defect | Backup exports or recovery results could be placed beside the managed bundle, making later ownership validation reject upgrade/removal. | Fixed: protect the entire installation container. Archive and result-path refusal tests pass. |
| Behavior/reporting defect | Installation locks and validation could fail before recovery reported its requested JSON result, bypassing the no-modal contract. | Fixed: report early failures without a modal; protect recorded custom data and archive/result aliases. Locked recovery and invalid destination regressions pass. |
| Behavior defect | Data or source paths inside the persistent installation-lock directory made later management refuse its own contents. | Fixed: reject overlapping lock-directory paths before installation. Regression passes. |
| Platform defect | Windows process flags in a conditional expression failed macOS static typing. | Fixed: use explicit platform guards. Strict mypy passes for both `win32` and `darwin`. |
| Behavior test gap | GUI uninstall consent lacked direct coverage. | Added blank-choice, declined-delete, keep, and confirmed-delete cases with exact retention and recorded-directory assertions. |
| Documentation clarity | Alternate-directory restore instructions did not distinguish installed and downloaded copies. | Clarified that installed copies use their recorded directory and a separate extracted bundle can restore elsewhere. |

No required behavior, readability, or coding-preference findings remain open. Desktop tests exercise failed-copy and failed-switch rollback, modified/unrecognized content, both dataset modes and sidecars, local recovery copies, retained exports, and running-copy locks. POSIX symlink cases remain part of native macOS CI rather than a claimed Windows result.

Windows sandbox restrictions prevented pytest temporary fixtures and build/browser child processes from running normally; those checks ran outside the sandbox. The backend's existing Starlette/httpx deprecation and deliberately unsupported-index reflection warnings remain unchanged.

## Manual acceptance record

Run the following on each platform/processor, using a downloaded artifact and fictional records. Record the OS version, CPU, package commit, tester/date, and phone model/browser. A missing result stays pending.

| Scenario | Windows x64 | macOS ARM64 | macOS x64 |
| --- | --- | --- | --- |
| Extract and install as a standard user on a clean machine without development tools | Pending | Pending | Pending |
| Open the installed GUI, create the first account, and view the application | Pending | Pending | Pending |
| Stop, close, relaunch, and sign in to the same saved records | Pending | Pending | Pending |
| Refuse a second running copy against the same data | Pending | Pending | Pending |
| Enable LAN access and sign in on a physical phone | Pending | Pending | Pending |
| Stop/close and confirm host and phone cannot reload | Pending | Pending | Pending |
| Upgrade from a separate bundle and retain saved records | Pending | Pending | Pending |
| Cancel uninstall and confirm no removal | Pending | Pending | Pending |
| Uninstall keeping data, reinstall, and sign in to the saved records | Pending | Pending | Pending |
| Explicitly delete saved data on uninstall and preserve an external backup | Pending | Pending | Pending |
| Record actual Windows/macOS trust prompts for the downloaded artifact | Pending | Pending | Pending |

Follow the [installation procedure](platform-lifecycle.md), including closing the installed launcher before upgrade/removal and selecting the correct recorded data directory. Repeat data-deletion checks only with disposable fictional data. Confirm both Sample and Live handling if both test datasets were created, and keep the test export outside the data and installation directories.

The user confirmed Windows launcher and physical-phone operation on 28 November 2026 for P03. That check predates the managed installation and is not a completed row above. Native Mac CI is automated execution, not manual Mac GUI or phone acceptance.

## Remaining acceptance

P13 and Milestone 4 stay open until manual platform lifecycle results are recorded. Windows code signing, Apple signing/notarization, and trusted distribution remain unresolved release limitations. Neither local frozen checks nor native CI establish the coach's actual Wi-Fi/firewall setup or a practiced off-host recovery arrangement.
