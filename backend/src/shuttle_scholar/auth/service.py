import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import uuid4

from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from shuttle_scholar.auth.domain import (
    AccountAlreadyExists,
    AuthenticationRequired,
    InvalidCredentials,
    IssuedSession,
    LoginThrottled,
    PermissionDenied,
    SessionDetails,
    SessionIdentity,
    SetupAlreadyComplete,
    UserProfile,
    UserRole,
)
from shuttle_scholar.config import DataMode, Settings
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    InstallationRecord,
    LessonRecord,
    LoginAttemptRecord,
    SessionRecord,
    UserRecord,
)
from shuttle_scholar.scheduling.sample_data import load_sample_lessons

SESSION_LIFETIME = timedelta(hours=12)
LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_FAILURE_LIMIT = 5
PASSWORD_HASHER = PasswordHash.recommended()


class AuthenticationService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def setup_required(self) -> bool:
        return self.session.get(InstallationRecord, 1) is None

    def bootstrap(
        self, business_name: str, display_name: str, email: str, password: str
    ) -> IssuedSession:
        if not self.setup_required():
            raise SetupAlreadyComplete("This installation already has an owner. Sign in instead.")

        business = BusinessRecord(id=str(uuid4()), name=business_name, timezone="Asia/Singapore")
        self.session.add(business)
        self.session.flush()
        owner = self._new_user(business.id, display_name, email, password, UserRole.OWNER)
        self.session.add(owner)
        self.session.flush()
        self.session.add(InstallationRecord(id=1, business_id=business.id))
        if self.settings.data_mode == DataMode.SAMPLE:
            for lesson in load_sample_lessons():
                self.session.add(
                    LessonRecord(
                        id=lesson.id,
                        business_id=business.id,
                        title=lesson.title,
                        starts_at=lesson.starts_at,
                        ends_at=lesson.ends_at,
                        venue_name=lesson.venue_name,
                        participant_count=lesson.participant_count,
                    )
                )
        issued = self._issue_session(owner)
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise SetupAlreadyComplete("This installation already has an owner.") from error
        return issued

    def login(self, email: str, password: str, client_address: str) -> IssuedSession:
        now = datetime.now(UTC)
        normalized_email = email.strip().casefold()
        attempt_key = self.hash_token(f"{client_address}\0{normalized_email}")
        attempt = self.session.get(LoginAttemptRecord, attempt_key)
        if (
            attempt is not None
            and attempt.window_started_at + LOGIN_WINDOW > now
            and attempt.failures >= LOGIN_FAILURE_LIMIT
        ):
            raise LoginThrottled("Too many sign-in attempts. Try again in 15 minutes.")

        user = self.session.scalar(select(UserRecord).where(UserRecord.email == normalized_email))
        stored_hash = user.password_hash if user is not None else self._dummy_password_hash()
        verified, updated_hash = PASSWORD_HASHER.verify_and_update(password, stored_hash)
        if not verified or user is None or not user.is_active:
            if attempt is None:
                attempt = LoginAttemptRecord(key=attempt_key, failures=0, window_started_at=now)
                self.session.add(attempt)
            elif attempt.window_started_at + LOGIN_WINDOW <= now:
                attempt.failures = 0
                attempt.window_started_at = now
            attempt.failures += 1
            self.session.commit()
            raise InvalidCredentials("Email or password is incorrect.")

        if updated_hash is not None:
            user.password_hash = updated_hash
        if attempt is not None:
            self.session.delete(attempt)
        issued = self._issue_session(user)
        self.session.commit()
        return issued

    def identify(self, token: str | None) -> SessionIdentity:
        if token is None or len(token) > 256:
            raise AuthenticationRequired("Sign in to continue.")
        token_hash = self.hash_token(token)
        record = self.session.get(SessionRecord, token_hash)
        if record is None or record.expires_at <= datetime.now(UTC):
            raise AuthenticationRequired("Your session has expired. Sign in again.")
        user = self.session.get(UserRecord, record.user_id)
        if user is None or not user.is_active:
            raise AuthenticationRequired("Sign in to continue.")
        return SessionIdentity(
            user=self._profile(user), csrf_token=record.csrf_token, token_hash=token_hash
        )

    def session_details(self, identity: SessionIdentity) -> SessionDetails:
        return SessionDetails(
            user=identity.user, csrf_token=identity.csrf_token, data_mode=self.settings.data_mode
        )

    def logout(self, identity: SessionIdentity) -> None:
        self.session.execute(
            delete(SessionRecord).where(SessionRecord.token_hash == identity.token_hash)
        )
        self.session.commit()

    def create_user(
        self,
        identity: SessionIdentity,
        display_name: str,
        email: str,
        password: str,
        role: UserRole,
    ) -> UserProfile:
        self._require_owner(identity)
        user = self._new_user(identity.user.business_id, display_name, email, password, role)
        self.session.add(user)
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise AccountAlreadyExists("An account with that email already exists.") from error
        return self._profile(user)

    def list_users(self, identity: SessionIdentity) -> tuple[UserProfile, ...]:
        self._require_owner(identity)
        users = self.session.scalars(
            select(UserRecord)
            .where(UserRecord.business_id == identity.user.business_id)
            .order_by(UserRecord.display_name, UserRecord.email)
        )
        return tuple(self._profile(user) for user in users)

    def _issue_session(self, user: UserRecord) -> IssuedSession:
        now = datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        self.session.execute(delete(SessionRecord).where(SessionRecord.expires_at <= now))
        self.session.add(
            SessionRecord(
                token_hash=self.hash_token(token),
                user_id=user.id,
                csrf_token=csrf_token,
                created_at=now,
                expires_at=now + SESSION_LIFETIME,
            )
        )
        return IssuedSession(
            details=SessionDetails(
                user=self._profile(user), csrf_token=csrf_token, data_mode=self.settings.data_mode
            ),
            token=token,
        )

    @staticmethod
    def _new_user(
        business_id: str, display_name: str, email: str, password: str, role: UserRole
    ) -> UserRecord:
        return UserRecord(
            id=str(uuid4()),
            business_id=business_id,
            display_name=display_name,
            email=email.strip().casefold(),
            password_hash=PASSWORD_HASHER.hash(password),
            role=role.value,
            is_active=True,
        )

    @staticmethod
    def _profile(user: UserRecord) -> UserProfile:
        return UserProfile(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            business_id=user.business_id,
            role=UserRole(user.role),
        )

    @staticmethod
    def _require_owner(identity: SessionIdentity) -> None:
        if identity.user.role != UserRole.OWNER:
            raise PermissionDenied("Only owners can manage application accounts.")

    @staticmethod
    @lru_cache(maxsize=1)
    def _dummy_password_hash() -> str:
        return PASSWORD_HASHER.hash(secrets.token_urlsafe(32))

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
