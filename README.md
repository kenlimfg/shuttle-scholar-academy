# Shuttle Scholar

A badminton coaching management application built with Angular 22 and FastAPI.

The application serves an Angular schedule through FastAPI. P02 persistence and local accounts are verified: SQLite storage, first-owner setup, sign-in, and owner-managed accounts. The schedule remains read-only. Packaged delivery is in progress; student/resource management follows.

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

This runs formatting and type checks, backend and frontend tests, the production build, and desktop/mobile browser tests. Browser tests start their own backend on port 8765 with an isolated dataset under `.cache/e2e`. Cross-platform installers remain future work.

See [P01 verification](docs/verification-p01.md) and [P02 verification / P03 status](docs/verification-p02-p03.md) for completed checks and their limits.

## Planning and next work

- [Requirements](docs/requirements.md): users, workflows, and scope.
- [Architecture](docs/architecture.md): application layers and intended local deployment.
- [Implementation plan](docs/implementation-plan.md): milestones and acceptance checks.
- [Coach review](docs/coach-review.md): business assumptions requiring validation.

Current work is **P03: prove packaged local operation**. Native builds, frozen-package smoke, and desktop tests pass on Windows x64 and both Mac architectures; manual launcher and phone checks remain pending. See [launcher instructions](desktop/README.md). Student/resource management follows under P04.
