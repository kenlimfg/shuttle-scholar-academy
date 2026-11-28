from ipaddress import ip_address
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from shuttle_scholar.auth.dependencies import (
    SESSION_COOKIE,
    AppSettings,
    AuthService,
    CurrentIdentity,
)
from shuttle_scholar.auth.domain import IssuedSession, UserRole
from shuttle_scholar.auth.service import SESSION_LIFETIME
from shuttle_scholar.config import DataMode, Settings

router = APIRouter(prefix="/auth", tags=["accounts"])
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Password = Annotated[str, Field(min_length=12, max_length=128)]


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    business_id: str
    role: UserRole


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user: UserResponse
    csrf_token: str
    data_mode: DataMode


class StatusResponse(BaseModel):
    setup_required: bool
    data_mode: DataMode


class BootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    display_name: DisplayName
    email: EmailStr
    password: Password


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName
    email: EmailStr
    password: Password
    role: UserRole


class UserListResponse(BaseModel):
    users: list[UserResponse]


def _is_loopback_host(host: str) -> bool:
    if host.casefold() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _session_response(
    issued: IssuedSession, response: Response, settings: Settings
) -> SessionResponse:
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )
    return SessionResponse.model_validate(issued.details)


@router.get("/status")
def status(service: AuthService, settings: AppSettings) -> StatusResponse:
    return StatusResponse(setup_required=service.setup_required(), data_mode=settings.data_mode)


@router.post("/bootstrap", status_code=201)
def bootstrap(
    body: BootstrapRequest,
    request: Request,
    response: Response,
    service: AuthService,
    settings: AppSettings,
) -> SessionResponse:
    if (
        request.client is None
        or not _is_loopback_host(request.client.host)
        or not _is_loopback_host(request.url.hostname or "")
    ):
        raise HTTPException(
            status_code=403, detail="Create the first owner on the hosting computer."
        )
    issued = service.bootstrap(
        body.business_name, body.display_name, str(body.email), body.password
    )
    return _session_response(issued, response, settings)


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService,
    settings: AppSettings,
) -> SessionResponse:
    client_address = request.client.host if request.client is not None else "unknown"
    issued = service.login(str(body.email), body.password, client_address)
    return _session_response(issued, response, settings)


@router.get("/session")
def current_session(identity: CurrentIdentity, service: AuthService) -> SessionResponse:
    return SessionResponse.model_validate(service.session_details(identity))


@router.post("/logout", status_code=204)
def logout(identity: CurrentIdentity, service: AuthService, settings: AppSettings) -> Response:
    service.logout(identity)
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, secure=settings.secure_cookies, samesite="strict"
    )
    return response


@router.get("/users")
def list_users(identity: CurrentIdentity, service: AuthService) -> UserListResponse:
    return UserListResponse(
        users=[UserResponse.model_validate(user) for user in service.list_users(identity)]
    )


@router.post("/users", status_code=201)
def create_user(
    body: CreateUserRequest, identity: CurrentIdentity, service: AuthService
) -> UserResponse:
    user = service.create_user(
        identity, body.display_name, str(body.email), body.password, body.role
    )
    return UserResponse.model_validate(user)
