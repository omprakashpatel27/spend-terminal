"""Shared SQLite plumbing: one private database file, opened safely for threads.

Each database is a single file (plus SQLite's -wal/-shm side files) in a folder
only the owner can open. Schema changes are numbered migrations tracked with
PRAGMA user_version, so an old file is upgraded in place on start-up.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator, Sequence

PRIVATE_DIR = 0o700
PRIVATE_FILE = 0o600


class SqliteDatabase:
    def __init__(self, path: str, migrations: Sequence[str]):
        """`migrations[i]` is the SQL that takes the schema from version i to i+1."""
        self.path = path
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, mode=PRIVATE_DIR, exist_ok=True)
        os.chmod(directory, PRIVATE_DIR)
        if not os.path.exists(path):
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT, PRIVATE_FILE))
        os.chmod(path, PRIVATE_FILE)

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "synchronous=NORMAL", "foreign_keys=ON",
                       "busy_timeout=5000", "secure_delete=ON"):
            self._conn.execute(f"PRAGMA {pragma}")
        self._migrate(migrations)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """All statements inside commit together or not at all."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def query(self, sql: str, params: Sequence = ()) -> list:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _migrate(self, migrations: Sequence[str]) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        for number in range(version, len(migrations)):
            with self.transaction() as conn:   # executescript() would commit early, so run one by one
                for statement in _statements(migrations[number]):
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {number + 1}")


def _statements(script: str) -> list:
    return [s.strip() for s in script.split(";") if s.strip()]
