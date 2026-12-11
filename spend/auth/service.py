"""Login, session validation and logout. Knows nothing about Flask or cookies.

Login = a Gmail address + app password. They are checked by logging in to
Gmail itself; if Gmail accepts them, the user is created (or updated), the app
password is stored encrypted for the background mail sync, and a session starts.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Callable, Dict, FrozenSet, List, Optional

from spend.auth.crypto import SecretCipher
from spend.auth.models import Session, User
from spend.auth.repositories import SessionRepository, UserRepository
from spend.mail.credentials import (
    CredentialVerifier, ImapCredentials, InvalidCredentialsError, MailServerUnavailableError,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginError(RuntimeError):
    """Shown to the user in the login form; never contains secrets."""


@dataclass(frozen=True)
class LoginResult:
    user: User
    session_token: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginThrottle:
    """At most `limit` failed logins per key in a sliding window (memory only)."""

    def __init__(self, limit: int = 5, window: timedelta = timedelta(minutes=15),
                 clock: Callable[[], datetime] = datetime.now):
        self._limit = limit
        self._window = window
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: Dict[str, List[datetime]] = {}

    def check(self, key: str) -> None:
        with self._lock:
            recent = self._recent(key)
            if len(recent) >= self._limit:
                wait = int((recent[0] + self._window - self._clock()).total_seconds() // 60) + 1
                raise LoginError(f"Too many failed attempts. Try again in {wait} min.")

    def failed(self, key: str) -> None:
        with self._lock:
            self._failures[key] = self._recent(key) + [self._clock()]

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def _recent(self, key: str) -> List[datetime]:
        cutoff = self._clock() - self._window
        return [t for t in self._failures.get(key, []) if t > cutoff]


class AuthService:
    def __init__(self, verifier: CredentialVerifier, users: UserRepository,
                 sessions: SessionRepository, cipher: SecretCipher,
                 throttle: Optional[LoginThrottle] = None,
                 allowed_emails: FrozenSet[str] = frozenset(),
                 session_ttl: timedelta = timedelta(days=30),
                 idle_timeout: timedelta = timedelta(days=7),
                 clock: Callable[[], datetime] = datetime.now):
        self._verifier = verifier
        self._users = users
        self._sessions = sessions
        self._cipher = cipher
        self._throttle = throttle or LoginThrottle(clock=clock)
        self._allowed = frozenset(e.lower() for e in allowed_emails)
        self._ttl = session_ttl
        self._idle = idle_timeout
        self._clock = clock

    @property
    def session_ttl(self) -> timedelta:
        return self._ttl

    # ---- login
    def login(self, email: str, app_password: str, client: str = "") -> LoginResult:
        email = (email or "").strip().lower()
        password = (app_password or "").replace(" ", "").strip()   # Google shows it in 4 groups
        if not EMAIL_RE.match(email) or not password:
            raise LoginError("Enter your Gmail address and app password.")
        if self._allowed and email not in self._allowed:
            raise LoginError(f"{email} is not allowed to use this dashboard.")

        key = f"{email}|{client}"
        self._throttle.check(key)
        try:
            self._verifier.verify(ImapCredentials(email, password))
        except InvalidCredentialsError:
            self._throttle.failed(key)
            raise LoginError("Gmail did not accept that address and app password. "
                             "Use an app password, not your normal Google password.")
        except MailServerUnavailableError:
            raise LoginError("Could not reach Gmail. Check your internet connection and try again.")
        self._throttle.succeeded(key)

        user = self._upsert_user(email, password)
        return LoginResult(user, self._create_session(user))

    def _upsert_user(self, email: str, password: str) -> User:
        now = self._clock()
        encrypted = self._cipher.encrypt(password)
        existing = self._users.by_email(email)
        if existing is None:
            user = User(id=uuid.uuid4().hex, email=email, app_password_enc=encrypted,
                        created_at=now, last_login_at=now)
        else:
            user = replace(existing, app_password_enc=encrypted, last_login_at=now)
        self._users.save(user)
        return user

    def _create_session(self, user: User) -> str:
        token = secrets.token_urlsafe(32)
        now = self._clock()
        self._sessions.save(Session(id=hash_token(token), user_id=user.id, created_at=now,
                                    expires_at=now + self._ttl, last_seen_at=now))
        self._sessions.delete_expired(now)
        return token

    # ---- per request
    def authenticate(self, session_token: Optional[str]) -> Optional[User]:
        if not session_token:
            return None
        session = self._sessions.get(hash_token(session_token))
        if session is None:
            return None
        now = self._clock()
        if not session.is_active(now, self._idle):
            self._sessions.delete(session.id)
            return None
        if now - session.last_seen_at > timedelta(minutes=5):   # avoid a write per request
            self._sessions.save(replace(session, last_seen_at=now))
        return self._users.get(session.user_id)

    def logout(self, session_token: Optional[str]) -> None:
        if session_token:
            self._sessions.delete(hash_token(session_token))
