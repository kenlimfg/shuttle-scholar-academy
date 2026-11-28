# Shuttle Scholar

A badminton coaching management application built with Angular 22 and FastAPI.

**P01 is implemented:** a responsive, read-only schedule displays one sample lesson from the API, including Singapore lesson times and loading, error, retry, and empty states. The backend serves the compiled frontend. Persistence, accounts, editing, and packaged installers are not implemented yet.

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

This runs formatting and type checks, backend and frontend tests, the production build, and desktop/mobile browser tests. Browser tests start their own backend on port 8765. Cross-platform installers remain future work.

See [P01 verification](docs/verification-p01.md) for the completed checks and their limits.

## Planning and next work

- [Requirements](docs/requirements.md): users, workflows, and scope.
- [Architecture](docs/architecture.md): application layers and intended local deployment.
- [Implementation plan](docs/implementation-plan.md): milestones and acceptance checks.
- [Coach review](docs/coach-review.md): business assumptions requiring validation.

Next is **P02: SQLite persistence and local accounts**, including business ownership, isolated sample data, and permission checks.
