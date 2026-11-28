import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from shuttle_scholar.scheduling.api import router as scheduling_router


def default_frontend_directory() -> Path:
    configured_directory = os.environ.get("SHUTTLE_FRONTEND_DIST")
    if configured_directory:
        return Path(configured_directory).resolve()

    repository_directory = Path(__file__).resolve().parents[3]
    return repository_directory / "frontend" / "dist" / "shuttle-scholar-academy" / "browser"


def create_app(static_directory: Path | None = None) -> FastAPI:
    application = FastAPI(title="Shuttle Scholar Academy", version="0.1.0")
    application.include_router(scheduling_router, prefix="/api/v1")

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
