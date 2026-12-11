"""Auth value objects."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional


@dataclass(frozen=True)
class User:
    id: str                      # our own random id
    email: str                   # Gmail address; also the login name
    app_password_enc: str        # Gmail app password, encrypted at rest
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None


@dataclass(frozen=True)
class Session:
    """Server-side session. `id` is the SHA-256 of the cookie token: the token
    itself is never stored, so a leaked sessions.csv cannot be replayed."""

    id: str
    user_id: str
    created_at: datetime
    expires_at: datetime
    last_seen_at: datetime

    def is_active(self, now: datetime, idle_timeout: timedelta) -> bool:
        return now < self.expires_at and now - self.last_seen_at < idle_timeout
