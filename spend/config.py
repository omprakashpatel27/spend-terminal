"""All tunables in one place."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from typing import FrozenSet, Optional

USER_DB_FILE = "spend.db"       # one per user: transactions + crawl progress
APP_DB_FILE = "app.db"          # users + sessions
# Files used before SQLite; imported once, then renamed *.imported.
TRANSACTIONS_FILE = "transactions.csv"
CRAWL_STATE_FILE = "crawl_state.json"


@dataclass(frozen=True)
class Settings:
    data_dir: str
    since: Optional[date] = None             # None = read the whole mailbox
    include_unknown_merchants: bool = True   # keep clear receipts from unlisted senders
    header_batch: int = 500                  # headers read per batch
    body_batch: int = 15                     # full emails per IMAP round trip
    backfill_pause: float = 1.0              # seconds between backfill batches
    idle_check_every: float = 60.0           # seconds between new-mail checks when synced
    error_retry: float = 30.0
    port: int = 5075
    secure_cookies: bool = False             # True when served over HTTPS
    allowed_emails: FrozenSet[str] = field(default_factory=frozenset)   # empty = anyone
    # Host names the server answers to (DNS-rebinding guard); empty = any.
    allowed_hosts: FrozenSet[str] = frozenset({"127.0.0.1", "localhost", "::1"})

    def workspace_dir(self, user_id: str) -> str:
        """Where one user's transactions and crawl progress live."""
        return os.path.join(self.data_dir, "users", user_id)

    def user_db(self, user_id: str) -> str:
        return os.path.join(self.workspace_dir(user_id), USER_DB_FILE)

    @property
    def app_db(self) -> str:
        return os.path.join(self.data_dir, APP_DB_FILE)

    @property
    def secret_key_file(self) -> str:
        return os.path.join(self.data_dir, "secret.key")

    @classmethod
    def from_env(cls, base_dir: str) -> "Settings":
        since = os.environ.get("SPEND_SINCE")   # e.g. 2020-01-01
        allowed = os.environ.get("SPEND_ALLOWED_EMAILS", "")
        return cls(
            data_dir=os.environ.get("SPEND_DATA_DIR") or os.path.join(base_dir, "data"),
            since=date.fromisoformat(since) if since else None,
            include_unknown_merchants=os.environ.get("SPEND_INCLUDE_UNKNOWN", "1") != "0",
            port=int(os.environ.get("SPEND_PORT", "5075")),
            secure_cookies=os.environ.get("SPEND_SECURE_COOKIES") == "1",
            allowed_emails=frozenset(e.strip().lower() for e in allowed.split(",") if e.strip()),
            allowed_hosts=frozenset({"127.0.0.1", "localhost", "::1"} | {
                h.strip().lower() for h in os.environ.get("SPEND_ALLOWED_HOSTS", "").split(",") if h.strip()}),
        )
