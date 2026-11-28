from dataclasses import dataclass
from enum import StrEnum

from shuttle_scholar.config import DataMode


class UserRole(StrEnum):
    OWNER = "owner"
    COACH = "coach"


@dataclass(frozen=True, slots=True)
class UserProfile:
    id: str
    email: str
    display_name: str
    business_id: str
    role: UserRole


@dataclass(frozen=True, slots=True)
class SessionIdentity:
    user: UserProfile
    csrf_token: str
    token_hash: str


@dataclass(frozen=True, slots=True)
class SessionDetails:
    user: UserProfile
    csrf_token: str
    data_mode: DataMode


@dataclass(frozen=True, slots=True)
class IssuedSession:
    details: SessionDetails
    token: str


class AuthenticationError(Exception):
    pass


class AuthenticationRequired(AuthenticationError):
    pass


class InvalidCredentials(AuthenticationError):
    pass


class PermissionDenied(AuthenticationError):
    pass


class SetupAlreadyComplete(AuthenticationError):
    pass


class AccountAlreadyExists(AuthenticationError):
    pass


class LoginThrottled(AuthenticationError):
    pass
