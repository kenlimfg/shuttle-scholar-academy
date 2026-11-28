# P06 capacity and resource verification

P06 adds an owner workspace for assigning several courts and coaches to draft or confirmed lessons. Capacity assessments use the saved player count and lesson-specific limits. Proposals, manual confirmations, local overlaps, rate snapshots, and incomplete cost estimates remain distinct. The [resource contract](lesson-resources.md) records the workflow and its boundaries.

## Checks

- Windows: Python 3.14.6, Node 24.15.0, and Microsoft Edge with desktop/mobile Playwright layouts; all scenarios use isolated fictional data.
- Ruff lint/format and strict mypy passed. **158 backend tests passed**, including both resource types, overlap boundaries, unknown/zero/overridden rates, exact rounding and safe-number limits, concurrency, business/role isolation, draft lifecycle changes, and restart preservation. Populated P05 draft and confirmed schemas upgrade without changing their lesson or participant snapshots.
- Prettier, application/spec/tool TypeScript checks, and the Angular production build passed. **75 frontend tests passed**, including stale and ordinary conflict recovery, unsaved-navigation guards, rate-unit selection, capacity edits, and exact cost previews.
- **27 browser tests passed** across desktop and phone layouts. New workflows cover six to seven players, proposed and confirmed resources, cost changes, overlap warnings, unknown versus zero rates, retained edits, and reloads. Total application tests: **260**.
- Desktop lint, format, strict typing, and **15 desktop lifecycle tests passed**. A fresh Windows frozen build passed assets, accounts/CSRF, timezone-based planning, resource confirmation states, zero-rate overrides, persistence after restart, and clean shutdown.
- Visual inspection at 1280 × 900 and 390 × 844 confirmed readable capacity/cost cards and assignment forms after the rate-unit fix. The browser checks also assert no horizontal page overflow with the resource editor visible.
- The full verification command initially stopped on an old browser expectation for the monthly-only navigation notice. After updating that expectation to the shared workspace notice, all 27 browser checks passed. This was test maintenance, not a failure of navigation protection. The existing migration-head assertion was also updated for P06.
- P06 remote CI is checked separately after publication. Native macOS builds were not rerun locally; manual macOS acceptance and P12/P13 recovery/lifecycle acceptance remain open.

## Review

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Error handling defect | Treating every resource-save 409 as stale would lock a draft when a resource became inactive or changed venue. | Only `stale_version` requires reloading. Ordinary conflicts remain editable; the focused conflict/recovery test passes. |
| Calculation defect | Floating-point intermediate multiplication could lose a cent for a supported large hourly rate. | Use integer half-up arithmetic. The regression uses 9007199254740900 minor units for 26 minutes and verifies 3903119677054390, alongside ordinary half-cent and overflow checks. |
| Display defect | Dynamic option values left a saved rate-unit selector blank despite an hourly saved rate. | Initialize serialized option values before selecting the unit. Component and desktop/mobile browser tests cover initial load, save, override, and reload; the visual recheck shows the selected unit. |
| Rebuild integrity | Increasing a lesson duration could make a saved resource estimate exceed the supported numeric range. | Validate resource estimates in the planning transaction and roll back the entire rebuild on overflow. The regression verifies unchanged lesson/resource state. |
| Label clarity | A newly proposed resource had not yet established a saved rate snapshot. | Distinguish its catalog rate when proposed from a persisted saved rate and its reset action. |

The review-code skill was applied during implementation and after the changes, including independent backend/frontend review and visual inspection. All actionable findings were addressed. The final recheck found no unresolved behavior defects or required readability changes.
