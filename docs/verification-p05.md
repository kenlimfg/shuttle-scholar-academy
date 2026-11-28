# P05 monthly planning verification

Owners can prepare dated lessons from current weekly defaults, save individual student exclusions, close/reopen dates, rebuild without duplicate identities, and confirm a month. Confirmation freezes planning snapshots and publishes active, open lessons to the schedule. Individual selections remain independent from closures and source activity. No attendance, charges, or credits are created by planning.

The [monthly planning contract](monthly-planning.md) describes the API, snapshot boundaries, and current-default generation. The migration extends existing lessons and retains P04 accounts, catalog records, memberships, and legacy lessons.

## Checks

- Windows: Python 3.14.6, Node 24.15.0, Microsoft Edge for desktop/mobile Playwright layouts, isolated fictional datasets.
- Ruff lint/format and strict mypy passed. **119 backend tests passed**, including four/five weekly dates, leap February, UTC month boundaries, date/timezone validation, retained IDs/exclusions, source changes, atomic failures, confirmation guards, concurrent generation/rebuilding, role/business isolation, and migration/restart preservation.
- Prettier and application/spec/tool TypeScript checks passed. **62 frontend tests passed**, covering monthly form state, unsaved selections, stale-version recovery, closures, confirmation, nullable venues, active class labels, and navigation/account/session-expiry integration. The Angular production build passed.
- **23 browser tests passed**, including the complete draft/exclusion/closure/rebuild/confirm flow and concurrent-edit recovery on desktop and phone layouts. The planning form's own horizontal-width check and unsaved-navigation guards pass. Total application tests: **204**.
- Desktop lint, format, and strict typing passed; **15 desktop lifecycle tests passed**.
- A Windows frozen build of the final source passed the extended smoke with temporary data: bundled assets, local accounts/CSRF, draft generation using packaged timezone data, unchanged legacy schedule, saved draft after restart, and listener shutdown.
- [Application CI](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46153661736) and [native CI](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46153661742) passed at `3b3717c`, including Windows x64, Mac ARM64, and Mac x64 packages. [PR #6](https://github.com/kenlimfg/shuttle-scholar-academy/pull/6) merged as `20e4f12`. Manual macOS acceptance and P12/P13 recovery/lifecycle acceptance remain open.

## Review

| Kind | Finding | Resolution |
| --- | --- | --- |
| Verification gap | The browser overflow assertion ran after navigating from monthly planning to Schedule. | Added the assertion while the draft, closure form, and student cards are visible. Both viewport runs passed. This was a test gap, not a demonstrated layout defect. |
| Incorrect label | Inactive occurrences could overwrite the active class name in the closure selector after renaming and changing weekdays. | Prefer active occurrence names. The regression includes an inactive December 28 after an active December 27 and passes. |
| Unsaved changes | Workspace navigation destroyed pending student date selections without Save or Discard. | Disable and guard workspace/account/sign-out navigation while selections are pending, with a clear notice. Save or Discard releases the guard, and session expiry clears it. Component integration tests and both browser layouts passed. |

Backend and packaging review found no actionable defects. The independent frontend recheck found both reported findings resolved; no required findings remain open. Stale flush handling was centralized during implementation so all planning writes use the same conflict response. Native CI is checked separately before merging.
