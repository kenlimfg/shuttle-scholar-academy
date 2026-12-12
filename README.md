# Shuttle Scholar

A badminton coaching management application built with Angular 22 and FastAPI.

The application serves Angular through FastAPI with SQLite storage and local accounts. Owners can manage students and coaching resources, prepare and confirm monthly lesson drafts, arrange courts and coaches, add trials or ad hoc participants, record attendance, move individual bookings, and record monthly or per-lesson charges and receipts. Missed-lesson reconciliation links makeups and later credits to their original bookings; financial figures separate lesson income, cash, balances, credits, and expenses. The month calendar is the home screen on desktops and phones.

## Development setup

Use Node **24.15.0** and Python **3.14.6**, recorded in [.node-version](.node-version) and [.python-version](.python-version). Run these commands from the repository root.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c backend/requirements.lock -e "backend[dev]"
```

macOS/Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -c backend/requirements.lock -e "backend[dev]"
```

If this Windows checkout has the optional portable Node runtime under `.tools/node-v24.15.0-win-x64`, select it before running npm. The runtime is ignored by Git and is not required when a compatible Node version is already installed:

```powershell
$env:PATH = "$PWD\.tools\node-v24.15.0-win-x64;$env:PATH"
```

Then install the JavaScript dependencies:

```sh
npm ci
```

## Run

Build and serve the complete application:

```sh
npm run build
npm run serve
```

Open [the local application](http://127.0.0.1:8000). Stop it with Ctrl+C.

On first launch, create an owner account on the host computer. There is no default password. Owners can create additional owner or coach accounts; only owners can manage accounts. Sign-in sessions expire after 12 hours and sign-out revokes the current session.

The default sample dataset stores its SQLite database in the current user's application-data directory. Set `SHUTTLE_DATA_DIR` to use another local directory. `SHUTTLE_DATA_MODE=sample` and `SHUTTLE_DATA_MODE=live` use separate databases and accounts; live mode starts empty. These settings do not copy data between modes. Keep real records out of the sample pilot.

For development, run `npm run dev:backend` and `npm run dev:frontend` in two terminals. Open [the frontend development server](http://localhost:4200); its API requests are proxied to the backend on port 8000. The backend binds to the local computer by default.

## Verify

Install the Chromium browser used by Playwright:

```sh
npx playwright install chromium
```

Alternatively, on Windows with Microsoft Edge installed, use `$env:PLAYWRIGHT_CHANNEL = "msedge"` in the current PowerShell session.

```sh
npm run verify
```

This runs formatting and type checks, backend and frontend tests, the production build, and desktop/mobile browser tests. Browser tests start their own backend on port 18765 with an isolated dataset under `.cache/e2e`, separate from the desktop launcher's default port 8765. Native packaging and managed installation checks run separately; see [desktop instructions](desktop/README.md).

See [P01 verification](docs/verification-p01.md), [P02/P03 verification](docs/verification-p02-p03.md), [P04 verification](docs/verification-p04.md), [P05 verification](docs/verification-p05.md), [P06 verification](docs/verification-p06.md), [P07 verification](docs/verification-p07.md), [P08 verification](docs/verification-p08.md), and [P09/P10 verification](docs/verification-p09-p10.md) for completed checks and their limits.

## Students and resources

Sign in as an owner and open **Settings** to define class types, venues, courts, and coaches. Rates can be left unset; an explicit zero means no charge. Class fees distinguish per-student and whole-lesson amounts, charged per lesson or hour. Generate bills separately after confirming the monthly plan.

Use **Settings → Participation types** to add and rename the ways students join lessons. A rename updates labels on existing bookings and attendance history after you acknowledge the warning; saved fees and payments stay unchanged. Each custom type uses either the lesson fee or an explicit fee. Deactivate a custom type to stop offering it for new bookings while retaining its history.

Use **Regular classes** for weekly times, usual teaching coaches and each class’s **Usual students** list. Teaching defaults apply to new lessons; substitutions apply only to the selected date. Use **Settings → Students** for contact details, billing preference, and usual classes. These supply defaults for monthly planning. Archive records instead of deleting them; **Show inactive** exposes archived records for editing and restoration. Active catalog dependants must be moved or archived before their resource can be archived. Saved lesson assignments retain an inactive-resource warning. If another operator saves first, your draft remains visible until you choose **Reload latest**.

## Calendar and phone access

**Calendar** opens the current business month. Choose a date for its lessons, then a lesson for the student list. Owners can record attendance, undo a mark, add a student, or handle advance notice directly. Select the court or coach row to record arrangements even when there is no shortage. Only explicitly selected matching dates share a court booking; no action reserves a venue. **Add lesson** creates one dated lesson without changing the weekly schedule. Other options, including billing and finances, remain available. See the [calendar and phone workflow details](docs/calendar.md).

## Monthly planning

Use **Plan [month]** beside the calendar month heading. The app prepares a draft from regular classes, with usual dates preselected and student replies tracked separately. Untick unavailable dates or skip the month for one student; confirm their listed dates once they reply. The main checklist saves changes as you go. Use **Continue planning** to return to the draft. Date closures, rebuilding the draft, and detailed selections remain available under planning tools.

**Skip lesson** and **Undo skip** apply to just one class on one date. **Confirm [month]** publishes active, open lessons. If replies are outstanding, review them or confirm anyway; publishing does not record replies, attendance, or charges. Use **Re-open plan** to draft corrections without taking lessons off the calendar. Confirm again to apply them, or discard the draft. Plans use current defaults rather than reconstructing historical enrolments. See the [monthly planning details](docs/monthly-planning.md).

## Lesson resources

Open **More tools → Monthly planning → Lesson resources**, choose a month and lesson, and review its court and coaching requirements. You can also use **Arrange resources** beside a planned lesson or open its resources from Calendar. Add resources as proposals, check availability and arrange bookings manually, then mark them confirmed and save. Recorded overlaps remain visible; suggestions do not verify external availability.

Capacity and rate overrides apply to the selected lesson. Cost estimates distinguish confirmed arrangements, proposals, and unknown rates. Saved rates remain separate from later catalog changes. See the [lesson resources details](docs/lesson-resources.md).

## Attendance

For last-minute joiners, open a lesson in Calendar and choose **Add student** on the roster. Register a new student inline when needed. **Attendance** also lets you add an existing student for one date and mark attendance. Trials require an explicit fee; enter zero for a free trial. An ad hoc booking can use the lesson's saved fee. These actions do not change usual classes or record payment.

From an upcoming lesson’s roster, expand the student’s name and choose **Move student** to record an agreed replacement, including one in another month. Use **Lesson options** on the roster to preview a whole-class reschedule or cancellation before applying it. The original booking and its missed-lesson status remain linked to the replacement. An unused excluded date can receive a move without losing the original planning exclusion. Review class suitability and resource capacity before moving. See the [attendance details](docs/attendance.md).

## Charges and receipts

Open **More tools → Billing**, choose a month, review the saved fees and billing preferences, and generate charges. Students awaiting a reply are not charged; a shared-fee group waits until all its included students have replied. Carried lessons are shown separately and never automatically deducted. Each monthly student has a combined bill; after-lesson students have a separate bill for each booking. Override an individual booking before charging when needed. Moving a booking retains one charge in its original month.

Use **Paid** to settle the relevant outstanding balance. **Advanced** shows individual charges and allocations and lets you record a partial receipt. Attendance remains separate from payment, and retries cannot record the same receipt twice. See the [billing details](docs/billing.md) for shared lesson fees, optional court costs, and correction boundaries.

## Missed lessons and figures

Open **More tools → Missed lessons** after recording an absence and generating its charge. Approve a paid absence for one makeup or a deduction from a later bill; cancelling an unpaid lesson creates no paid credit. Reverse mistaken decisions explicitly while retaining their history. See the [missed-lesson details](docs/missed-lessons.md) for eligibility, partial-payment boundaries, and version protection.

Open **More tools → Figures** to inspect confirmed lessons, daily estimates, and monthly totals by currency. Income, cash received, outstanding fees, and unused credits stay separate. Add expenses to a lesson or the month; general monthly costs are not spread across lessons or days. Unknown prices make profit incomplete, and proposed resources remain separate from booked costs. See the [figures and expense details](docs/lesson-figures.md).

## Backup and recovery

Stop the application in the desktop launcher, then use **Save backup** to export the selected sample/live dataset to a new `.ssbackup` file outside the data directory and application bundle. Keep a copy on protected off-host storage. **Restore backup** validates the archive and stages any upgrade before replacing records, retains a recovery copy of existing data, and requires everyone to sign in again. Schema upgrades automatically save a local recovery archive before changing existing records. See the [backup, restore, and upgrade procedure](docs/backup-and-recovery.md).

## Install, upgrade, and uninstall

Extract the archive for Windows x64, macOS Apple Silicon, or macOS Intel, then use **Manage installation** in its launcher to install a dedicated per-user copy. Its installation record retains the external data location for later launches. Upgrades and uninstall run from a separate extracted bundle with the installed launcher closed. Uninstall requires an explicit choice to keep or delete saved data; external backups remain separate. Follow the [platform lifecycle procedure](docs/platform-lifecycle.md).

The pilot creates no startup items or firewall rules and uses unsigned application bundles. Clean-machine GUI and physical-phone checks remain pending for P13, as recorded in [platform verification](docs/verification-p13.md).

## Planning and next work

- [Requirements](docs/requirements.md): users, workflows, and scope.
- [Architecture](docs/architecture.md): application layers and intended local deployment.
- [Implementation plan](docs/implementation-plan.md): milestones and acceptance checks.
- [Coach review](docs/coach-review.md): business assumptions requiring validation.

P03 native builds and automated package checks pass on Windows x64 and both Mac architectures. The user confirmed Windows launcher and phone access for P03; this predates P13 installation changes. P13 implements managed installation, upgrade, and explicit uninstall data choices, while manual platform acceptance remains open. See [launcher instructions](desktop/README.md), [P11 verification](docs/verification-p11.md), [P12 recovery verification](docs/verification-p12.md), and [P13 lifecycle verification](docs/verification-p13.md). P14 prepares the coach demonstration once its prerequisites are satisfied.
