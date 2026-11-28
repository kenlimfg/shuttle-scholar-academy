import secrets
from collections.abc import Iterator
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.auth.service import AuthenticationService
from shuttle_scholar.config import Settings
from shuttle_scholar.persistence.database import Database

SESSION_COOKIE = "shuttle_session"


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_database_session(request: Request) -> Iterator[Session]:
    database = cast(Database, request.app.state.database)
    with database.open_session(write=request.method not in {"GET", "HEAD", "OPTIONS"}) as session:
        yield session


DatabaseSession = Annotated[Session, Depends(get_database_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_authentication_service(
    session: DatabaseSession, settings: AppSettings
) -> AuthenticationService:
    return AuthenticationService(session, settings)


AuthService = Annotated[AuthenticationService, Depends(get_authentication_service)]


def get_current_identity(request: Request, service: AuthService) -> SessionIdentity:
    identity = service.identify(request.cookies.get(SESSION_COOKIE))
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf_token = request.headers.get("X-CSRF-Token", "")
        if not csrf_token.isascii() or not secrets.compare_digest(csrf_token, identity.csrf_token):
            raise HTTPException(
                status_code=403, detail="The request is missing a valid CSRF token."
            )
    return identity


CurrentIdentity = Annotated[SessionIdentity, Depends(get_current_identity)]
