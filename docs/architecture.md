# Architecture plan

Status: P01/P02 are verified, P03 native packaging checks and Windows/phone acceptance passed, P04 adds student/resource management, P05 adds monthly drafts and confirmation, P06 adds lesson resource planning, P07 adds attendance and linked booking moves, P08 adds charges and receipts, P09 adds missed-lesson reconciliation, and P10 adds lesson/period figures and expenses. Manual macOS acceptance remains open. See the [foundation verification record](./verification-p01.md), [P02/P03 verification](./verification-p02-p03.md), [P04 verification](./verification-p04.md), [P05 verification](./verification-p05.md), [P06 verification](./verification-p06.md), [P07 verification](./verification-p07.md), [P08 verification](./verification-p08.md), [P09/P10 verification](./verification-p09-p10.md), and [implementation plan](./implementation-plan.md). Technology references were checked on 28 November 2026. Read this alongside the [requirements](./requirements.md) and [coach review](./coach-review.md).

## Application shape

P11 adds a monthly calendar and phone agenda, with owner navigation into the selected lesson's existing workflows. Its authenticated calendar read combines schedule snapshots with the reporting service's calculations; coach responses omit financials. It introduces no migration. See the [calendar contract](calendar.md) and [verification](verification-p11.md).

P12 adds local backup/restore through the host launcher, a directory lock shared with development servers, consistent SQLite snapshots, and pre-upgrade recovery archives. Restoration validates and migrates a staged copy before replacing the selected dataset and revokes restored sessions. Backup files include all accounts and business records in that dataset, so recovery stays on the host rather than exposing a business-scoped HTTP endpoint. See the [recovery procedure](backup-and-recovery.md) and [verification](verification-p12.md).

P13 adds application-managed per-user bundle installation through the host launcher and packaged command line. A separate downloaded bundle manages the installed copy, whose manifest records its external data directory and owned files. Upgrade and uninstall share an installation lock with the installed launcher; they require it to be closed. The [lifecycle procedure](platform-lifecycle.md) and [verification record](verification-p13.md) distinguish implementation from pending manual platform acceptance.

Use **Angular 22, FastAPI, and SQLite** for the local proof of concept. Keep frontend, backend, tests, and packaging in one repository. FastAPI serves the compiled Angular assets and API through one application address. A thin local launcher starts the server, opens the browser, and shows server status and the address phones can use.

Use standalone Angular components and signals for suitable UI state, with RxJS for asynchronous streams where useful. Angular 22 is active; Angular 20 reaches its published support end on 28 November 2026. FastAPI provides typed request validation and API documentation. These framework features support the implementation; business rules remain explicitly designed and tested. [Angular releases](https://angular.dev/reference/releases), [FastAPI features](https://fastapi.tiangolo.com/features/).

One designated computer owns the running server and database. Computer and phone browsers use that same server. Independent installations have separate data; synchronizing multiple installations is outside the pilot.

## Structure and coding conventions

Organize around students, scheduling, resources, billing, and reporting. Within these feature boundaries, separate:

- **Presentation/API:** Angular views, request validation, authentication, and response formatting.
- **Application services:** workflows such as preparing a month, moving a booking, recording attendance, and receiving payment; these own transaction boundaries.
- **Domain rules:** capacity, pricing, credits, and financial calculations, expressed as focused, testable business logic.
- **Persistence:** database models, queries, migrations, and storage operations.

SQLAlchemy 2 handles persistence and Alembic applies versioned migrations at startup. Use their capabilities directly where appropriate; avoid generic repository wrappers that merely rename ORM methods. Keep business calculations independent of HTTP handlers and UI components.

Use strict TypeScript, Python type hints, descriptive names, focused functions, and consistent formatting. Comments explain unusual decisions or constraints; names and structure explain routine behavior. Keep setup and architecture documentation concise.

## Data model and consistency

The initial model should cover:

| Area | Main records |
| --- | --- |
| People | Student, guardian contact, coach, application account |
| Class definitions | Custom class type, fee amount and charging unit, capacity defaults |
| Scheduling | Recurring series, student enrolment, dated lesson, participant booking, attendance |
| Resources | Venue, court, court booking, coach assignment and agreed rate |
| Billing | Billing period, charge, payment, payment allocation, credit and adjustment |
| Expenses | Expense amount, description, month, optional lesson association, and reversal status |

Store money as integer minor units with a currency, never binary floating-point. Snapshot agreed fees and costs onto charges/bookings so changing defaults does not rewrite history. Distinguish per-person, per-pair, per-lesson, and hourly charging explicitly.

Use SGD and Asia/Singapore as provisional sample defaults, subject to the coach review. Define calendar dates, recurring local times, and timestamp conversion consistently; store event timestamps in UTC while retaining the business timezone for scheduling and display.

Credits need an origin, value or entitlement, remaining balance, and recorded use. A move or makeup lesson must not also produce an unintended additional credit. Revenue attributed to lessons, payments received, and outstanding balances remain separate calculations. The sample demonstration uses unchanged rates and the provisional policy in the coach review. Validate rate-change and other unresolved credit policies before live use; they do not block implementing the sample workflows.

The shared backend is authoritative. Use database constraints and transactions for capacity-sensitive booking changes, charges, payment allocations, and credits. Protect against stale edits by the two operators and make retried submissions idempotent: repeated payment or month-generation requests must not create duplicates. UI checks alone are insufficient.

Associate business-owned records and accounts with a business identifier from the beginning. The pilot exposes one business; cross-business isolation tests establish a foundation for later expansion. Subscription billing, self-service onboarding, and full SaaS administration are deferred.

P04 implements the owner-only catalog in the backend's `management` feature and the frontend's `academy` feature. Full updates require the current version; stale versions return a distinct conflict code. Business-scoped composite foreign keys enforce reference ownership. Archiving retains records, and student regular-class memberships are retained join rows that can be deactivated and restored. Those memberships describe current planning defaults. Rates remain nullable until configured, with explicit zero preserved separately.

P05's `planning` feature expands those defaults into monthly plans, dated lessons, and student selections. One plan version protects its atomic changes. Rebuilds retain occurrence/participant IDs and independent exclusions/closures; confirmation freezes snapshots and publishes the open lessons. Legacy lessons stay outside regeneration. See the [planning contract](monthly-planning.md) for the snapshot and future-work boundaries.

P06's `lesson_resources` feature owns court/coach allocations, rate snapshots and overrides, capacity assessment, and local overlap warnings. Resource writes advance the lesson's resource version and its monthly plan version; planning changes advance resource versions. SQLite writer reservation serializes these checks. Timetable changes reset resource confirmations, while closures and removed occurrences stop contributing overlap warnings. Costs use integer arithmetic with per-resource half-up rounding. See the [resource contract](lesson-resources.md).

P07's `attendance` feature adds per-booking attendance, trial/ad hoc additions, and atomic moves between confirmed lessons. The participant retains its original fee, currency, duration, and billing preference. Move records link the source, replacement, and root booking with business-scoped foreign keys and unique source/target constraints. Operational inclusion is distinct from the saved planning selection, so a previously excluded date can receive a move without rewriting that exclusion. Roster versions guard edits; additions and moves also invalidate resource and monthly-plan versions and update headcounts. Attendance does not create financial records. See the [attendance contract](attendance.md).

P08's `billing` feature groups immutable charges into monthly or per-booking bills. Charges reference original bookings, so linked moves retain one financial origin. Pre-charge overrides update the booking agreement explicitly. Receipts and allocations determine balances independently of attendance; bill versions and SQLite writer reservations serialize generation and payment. A durable request fingerprint makes receipt retries safe, including a settlement that originally found a zero balance. Shared lesson fees use deterministic integer splits, with optional confirmed court costs. See the [billing contract](billing.md).

P09's `reconciliation` feature keeps one entitlement per original charge. A fully paid absence can fund a linked makeup or a deduction from a later bill; an unpaid cancellation waives debt without creating credit. Approval checks both roster and bill versions, and consumption checks the entitlement and destination versions in one transaction. Credit allocations and unpaid waivers adjust balances separately from cash receipts. Reversal retains decision events and deactivates credit allocations rather than erasing them. See the [missed-lesson contract](missed-lessons.md).

P10's `reporting` feature assigns income once to the current booking in a move chain, accounting for approved absences and deductions. Confirmed resource snapshots and explicit lesson expenses determine lesson/day estimates; general expenses affect only the month. Figures remain separate by currency, and unknown fees or confirmed rates produce incomplete profit. Cash dates use each original bill's saved timezone; outstanding fees follow the bill month, while unused credits show the current available balance. Expense creation uses a durable request fingerprint, edits require versions, and reversals retain the record. See the [figures contract](lesson-figures.md).

## Local access and authentication

The local pilot uses application accounts. Google sign-in is planned for hosted deployment: Google's web redirect rules require HTTPS and reject raw IP addresses except localhost. On a phone, localhost refers to the phone, not the hosting computer. [Google redirect requirements](https://developers.google.com/identity/protocols/oauth2/web-server#uri-validation).

First-owner setup is restricted to the host's loopback address. Passwords use Argon2; opaque sessions are stored by token hash and expire after 12 hours. Session cookies are HttpOnly and SameSite Strict. Authenticated changes require a CSRF token; cross-origin writes are rejected. Owners manage accounts, while authenticated coaches can access their business's schedule. Database queries obtain business identity from the session. Sample and live modes use separate files and independently initialized accounts.

Phone access requires the host to be awake, the server running, and both devices on a network that permits communication. The launcher should display the current LAN address, optionally as a QR code. Local accounts can support use without internet while the LAN remains available. Independent offline phone operation and later synchronization are deferred.

LAN exposure must be explicit. Where needed, create an application-specific firewall rule restricted to appropriate private networks; never disable the firewall. The sample-data pilot may use a trusted LAN with its transport limitation documented. Before real records are introduced, validate authentication, authorization, secure sessions, and protected HTTPS transport. The exact local HTTPS setup remains an implementation decision; do not assume home Wi-Fi provides application-level encryption.

## Packaging and lifecycle

PyInstaller packages the Python runtime, backend, database migrations, and compiled frontend separately for Windows x64, macOS ARM64, and macOS x64. The coach does not install Python, Node, Docker, or development tools. Build and verify each platform/processor independently; native CI preserves macOS bundle symbolic links in its archives. [PyInstaller packaging](https://pyinstaller.org/en/stable/operating-mode.html).

The launcher installs a copy into a dedicated user-selected directory, recording the external data location and a file inventory. It refuses overlapping source/installation/data paths and verifies managed contents before replacing or removing them. Upgrade stages a replacement and can restore the prior bundle if promotion fails. Database migration is a separate startup operation with a pre-upgrade backup and documented recovery path.

The installed launcher holds an installation lock for its lifetime, including while its server is stopped. A separate bundle performs upgrade or uninstall after that launcher closes. Uninstall requires an explicit keep/delete data choice; deletion covers the recognized Sample and Live files and local recovery copies in the recorded data directory, while external exports remain separate. Modified or unknown installed files block upgrade/removal, and unknown data contents block deletion.

This pilot adds no startup/login integration, native installer registration, shortcuts, or firewall rules. Those items therefore have no application-owned removal step. Start-at-login and native MSI/pkg distribution remain future decisions; user-created shortcuts and network rules stay user-managed. The launcher prevents duplicate data-directory servers and exposes start/stop status; closing it stops the server.

Smooth macOS distribution includes signing and notarization. Apple Developer Program membership currently costs US$99/year, with regional variation; signing and build infrastructure are separate from hosting costs. [Apple distribution](https://developer.apple.com/developer-id/), [membership pricing](https://developer.apple.com/programs/enroll/).

## Storage, hosting, and verification

SQLite stays on the host's local disk; devices access the API rather than opening the database over a network share. Its single-writer behavior is suitable for this small pilot with brief transactions. [SQLite suitability](https://www.sqlite.org/whentouse.html).

Provide consistent backup/export and tested restore. Keep a recoverable copy outside the application directory and off the host, so computer failure cannot remove the only copy. Sample data must remain isolated from any later live dataset; migration to real use is a controlled step.

Future managed hosting uses PostgreSQL with a rehearsed data transfer, integrity checks, and rollback plan. ORM portability does not eliminate database differences. Test schema migrations and financial/scheduling behavior against both databases before moving data.

Local use has no hosting subscription. Reassess a small managed deployment around US$15/month initially, with roughly US$30/month headroom, against current provider pricing and measured needs. These are planning allowances, not fixed quotes; distribution and optional services are additional. [Render pricing](https://render.com/pricing).

Automated checks cover the P01/P02 foundation and accounts, P04–P11 business workflows, persistence and API integration, permissions and business isolation, concurrent/retried writes, and desktop/mobile browser journeys. P12 adds backup/restore, populated-schema upgrades, failed-migration rollback, and packaged recovery checks. P13 adds managed installation, upgrade, and both uninstall choices to automated package coverage. Clean-machine GUI and physical-phone lifecycle acceptance remain open independently for each platform; automated package checks do not satisfy them. P14 prepares the coach demonstration.
