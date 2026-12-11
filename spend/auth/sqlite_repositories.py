"""SQLite storage for users and sessions (app.db)."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from spend.auth.models import Session, User
from spend.auth.repositories import SessionRepository, UserRepository, _fmt, _parse
from spend.storage.sqlite_db import SqliteDatabase

MIGRATIONS = (
    # v1
    """
    CREATE TABLE users (
        id               TEXT PRIMARY KEY,
        email            TEXT NOT NULL UNIQUE COLLATE NOCASE,
        app_password_enc TEXT NOT NULL DEFAULT '',
        imap_host        TEXT NOT NULL DEFAULT 'imap.gmail.com',
        imap_port        INTEGER NOT NULL DEFAULT 993,
        created_at       TEXT NOT NULL DEFAULT '',
        last_login_at    TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE sessions (
        id           TEXT PRIMARY KEY,
        user_id      TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        created_at   TEXT NOT NULL,
        expires_at   TEXT NOT NULL,
        last_seen_at TEXT NOT NULL
    );
    CREATE INDEX idx_sessions_user ON sessions (user_id);
    CREATE INDEX idx_sessions_expiry ON sessions (expires_at)
    """,
)


def open_app_database(path: str) -> SqliteDatabase:
    return SqliteDatabase(path, MIGRATIONS)


class SqliteUserRepository(UserRepository):
    def __init__(self, db: SqliteDatabase):
        self._db = db

    def get(self, user_id: str) -> Optional[User]:
        rows = self._db.query("SELECT * FROM users WHERE id = ?", (user_id,))
        return _user(rows[0]) if rows else None

    def by_email(self, email: str) -> Optional[User]:
        rows = self._db.query("SELECT * FROM users WHERE email = ?", ((email or "").strip().lower(),))
        return _user(rows[0]) if rows else None

    def save(self, user: User) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO users (id, email, app_password_enc, imap_host, imap_port,
                                      created_at, last_login_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (id) DO UPDATE SET
                       email = excluded.email, app_password_enc = excluded.app_password_enc,
                       imap_host = excluded.imap_host, imap_port = excluded.imap_port,
                       created_at = excluded.created_at, last_login_at = excluded.last_login_at""",
                (user.id, user.email.lower(), user.app_password_enc, user.imap_host, user.imap_port,
                 _fmt(user.created_at), _fmt(user.last_login_at)))

    def all(self) -> List[User]:
        return [_user(r) for r in self._db.query("SELECT * FROM users ORDER BY created_at")]


class SqliteSessionRepository(SessionRepository):
    def __init__(self, db: SqliteDatabase):
        self._db = db

    def get(self, session_id: str) -> Optional[Session]:
        rows = self._db.query("SELECT * FROM sessions WHERE id = ?", (session_id,))
        if not rows:
            return None
        r = rows[0]
        return Session(id=r["id"], user_id=r["user_id"], created_at=_parse(r["created_at"]),
                       expires_at=_parse(r["expires_at"]), last_seen_at=_parse(r["last_seen_at"]))

    def save(self, session: Session) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sessions (id, user_id, created_at, expires_at, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (session.id, session.user_id, _fmt(session.created_at), _fmt(session.expires_at),
                 _fmt(session.last_seen_at)))

    def delete(self, session_id: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def delete_expired(self, now: datetime) -> int:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (_fmt(now),)).rowcount


def _user(row) -> User:
    return User(id=row["id"], email=row["email"], app_password_enc=row["app_password_enc"],
                imap_host=row["imap_host"], imap_port=row["imap_port"],
                created_at=_parse(row["created_at"]), last_login_at=_parse(row["last_login_at"]))
