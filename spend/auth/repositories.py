"""User and session storage. Interfaces first; CSV implementations (now only read
once, to import old files into SQLite) below."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, List, Optional

from spend.auth.models import Session, User
from spend.storage.csv_table import CsvTable

DATE_FMT = "%Y-%m-%d %H:%M:%S"
OWNER_ONLY = 0o600


def _fmt(moment: Optional[datetime]) -> str:
    return moment.strftime(DATE_FMT) if moment else ""


def _parse(value: str) -> Optional[datetime]:
    return datetime.strptime(value, DATE_FMT) if value else None


class UserRepository(ABC):
    @abstractmethod
    def get(self, user_id: str) -> Optional[User]:
        ...

    @abstractmethod
    def by_email(self, email: str) -> Optional[User]:
        ...

    @abstractmethod
    def save(self, user: User) -> None:
        ...

    @abstractmethod
    def all(self) -> List[User]:
        ...


class SessionRepository(ABC):
    @abstractmethod
    def get(self, session_id: str) -> Optional[Session]:
        ...

    @abstractmethod
    def save(self, session: Session) -> None:
        ...

    @abstractmethod
    def delete(self, session_id: str) -> None:
        ...

    @abstractmethod
    def delete_expired(self, now: datetime) -> int:
        ...


class CsvUserRepository(UserRepository):
    COLUMNS = ("id", "email", "app_password_enc", "imap_host", "imap_port",
               "created_at", "last_login_at")

    def __init__(self, path: str):
        self._table = CsvTable(path, self.COLUMNS, "id", file_mode=OWNER_ONLY)

    def get(self, user_id: str) -> Optional[User]:
        row = self._table.get(user_id)
        return self._to_user(row) if row else None

    def by_email(self, email: str) -> Optional[User]:
        email = email.strip().lower()
        rows = self._table.find(lambda r: r["email"].lower() == email)
        return self._to_user(rows[0]) if rows else None

    def save(self, user: User) -> None:
        self._table.put({
            "id": user.id, "email": user.email, "app_password_enc": user.app_password_enc,
            "imap_host": user.imap_host, "imap_port": str(user.imap_port),
            "created_at": _fmt(user.created_at), "last_login_at": _fmt(user.last_login_at),
        })

    def all(self) -> List[User]:
        return [self._to_user(r) for r in self._table.all()]

    @staticmethod
    def _to_user(row: Dict[str, str]) -> User:
        return User(
            id=row["id"], email=row["email"], app_password_enc=row["app_password_enc"],
            imap_host=row["imap_host"] or "imap.gmail.com", imap_port=int(row["imap_port"] or 993),
            created_at=_parse(row["created_at"]), last_login_at=_parse(row["last_login_at"]),
        )


class CsvSessionRepository(SessionRepository):
    COLUMNS = ("id", "user_id", "created_at", "expires_at", "last_seen_at")

    def __init__(self, path: str):
        self._table = CsvTable(path, self.COLUMNS, "id", file_mode=OWNER_ONLY)

    def all(self) -> List[Session]:
        return [s for s in (self.get(r["id"]) for r in self._table.all()) if s]

    def get(self, session_id: str) -> Optional[Session]:
        row = self._table.get(session_id)
        if not row:
            return None
        return Session(
            id=row["id"], user_id=row["user_id"], created_at=_parse(row["created_at"]),
            expires_at=_parse(row["expires_at"]), last_seen_at=_parse(row["last_seen_at"]),
        )

    def save(self, session: Session) -> None:
        self._table.put({
            "id": session.id, "user_id": session.user_id, "created_at": _fmt(session.created_at),
            "expires_at": _fmt(session.expires_at), "last_seen_at": _fmt(session.last_seen_at),
        })

    def delete(self, session_id: str) -> None:
        self._table.delete(session_id)

    def delete_expired(self, now: datetime) -> int:
        return self._table.delete_where(lambda r: _parse(r["expires_at"]) <= now)
