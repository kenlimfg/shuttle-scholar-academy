import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint

from shuttle_scholar.attendance.api import router as attendance_router
from shuttle_scholar.auth.api import router as authentication_router
from shuttle_scholar.auth.domain import (
    AccountAlreadyExists,
    AuthenticationError,
    AuthenticationRequired,
    InvalidCredentials,
    LoginThrottled,
    PermissionDenied,
    SetupAlreadyComplete,
)
from shuttle_scholar.billing.api import router as billing_router
from shuttle_scholar.config import Settings
from shuttle_scholar.lesson_resources.api import router as lesson_resources_router
from shuttle_scholar.management.api import router as management_router
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, StaleCatalogVersion
from shuttle_scholar.persistence.database import Database
from shuttle_scholar.persistence.locking import DataDirectoryLock
from shuttle_scholar.planning.api import router as planning_router
from shuttle_scholar.planning.domain import PlanningValidationError
from shuttle_scholar.reconciliation.api import router as reconciliation_router
from shuttle_scholar.reporting.api import router as reporting_router
from shuttle_scholar.scheduling.api import router as scheduling_router


def default_frontend_directory() -> Path:
    configured_directory = os.environ.get("SHUTTLE_FRONTEND_DIST")
    if configured_directory:
        return Path(configured_directory).resolve()

    repository_directory = Path(__file__).resolve().parents[3]
    return repository_directory / "frontend" / "dist" / "shuttle-scholar-academy" / "browser"


def create_app(
    static_directory: Path | None = None,
    settings: Settings | None = None,
    *,
    directory_lock_held: bool = False,
) -> FastAPI:
    app_settings = settings if settings is not None else Settings.from_environment()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        directory_lock = None if directory_lock_held else DataDirectoryLock(app_settings.data_dir)
        database = Database(app_settings.database_path, data_mode=app_settings.data_mode)
        try:
            if directory_lock is not None:
                directory_lock.acquire()
            database.initialize()
            application.state.database = database
            yield
        finally:
            database.close()
            if directory_lock is not None:
                directory_lock.release()

    application = FastAPI(title="Shuttle Scholar Academy", version="0.1.0", lifespan=lifespan)
    application.state.settings = app_settings
    application.include_router(scheduling_router, prefix="/api/v1")
    application.include_router(authentication_router, prefix="/api/v1")
    application.include_router(management_router, prefix="/api/v1")
    application.include_router(planning_router, prefix="/api/v1")
    application.include_router(lesson_resources_router, prefix="/api/v1")
    application.include_router(attendance_router, prefix="/api/v1")
    application.include_router(billing_router, prefix="/api/v1")
    application.include_router(reconciliation_router, prefix="/api/v1")
    application.include_router(reporting_router, prefix="/api/v1")

    @application.exception_handler(PlanningValidationError)
    async def planning_validation_error(
        request: Request, error: PlanningValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @application.exception_handler(CatalogNotFound)
    async def catalog_not_found(request: Request, error: CatalogNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @application.exception_handler(CatalogConflict)
    async def catalog_conflict(request: Request, error: CatalogConflict) -> JSONResponse:
        code = "stale_version" if isinstance(error, StaleCatalogVersion) else "conflict"
        return JSONResponse(status_code=409, content={"detail": str(error), "code": code})

    @application.middleware("http")
    async def protect_api_requests(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        origin = request.headers.get("origin")
        expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        allowed_origins = {
            expected_origin.casefold(),
            *(value.casefold() for value in app_settings.trusted_origins),
        }
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and origin is not None
            and origin.rstrip("/").casefold() not in allowed_origins
        ):
            return JSONResponse(
                status_code=403,
                content={"detail": "Requests must come from this application's origin."},
                headers={"Cache-Control": "no-store"},
            )
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(AuthenticationError)
    async def authentication_error(request: Request, error: AuthenticationError) -> JSONResponse:
        status_codes: dict[type[AuthenticationError], int] = {
            AuthenticationRequired: 401,
            InvalidCredentials: 401,
            PermissionDenied: 403,
            SetupAlreadyComplete: 409,
            AccountAlreadyExists: 409,
            LoginThrottled: 429,
        }
        return JSONResponse(
            status_code=status_codes.get(type(error), 500),
            content={"detail": str(error)},
            headers={"Retry-After": "900"} if isinstance(error, LoginThrottled) else None,
        )

    @application.get("/api/v1/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    frontend_directory = (
        static_directory.resolve() if static_directory is not None else default_frontend_directory()
    )
    index_file = frontend_directory / "index.html"

    @application.get("/", include_in_schema=False)
    @application.get("/schedule", include_in_schema=False)
    def frontend() -> FileResponse:
        if not index_file.is_file():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Frontend build not found. Build the Angular frontend and restart the server."
                ),
            )
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    if frontend_directory.is_dir():
        application.mount(
            "/",
            StaticFiles(directory=frontend_directory, html=False),
            name="frontend-assets",
        )

    return application


app = create_app()
