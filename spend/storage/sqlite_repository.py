"""SQLite storage for one user's transactions and crawl progress (spend.db)."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, fields
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from spend.domain.models import AmountSource, Item, Transaction
from spend.storage.crawl_state import CrawlState, CrawlStateStore
from spend.storage.dedupe import DedupePolicy
from spend.storage.repository import TransactionRepository
from spend.storage.sqlite_db import SqliteDatabase

DATE_FMT = "%Y-%m-%d %H:%M:%S"

MIGRATIONS = (
    # v1
    """
    CREATE TABLE transactions (
        dedupe_key    TEXT PRIMARY KEY,
        id            TEXT NOT NULL,
        paid_at       TEXT NOT NULL,
        merchant      TEXT NOT NULL,
        section       TEXT NOT NULL DEFAULT '',
        vendor        TEXT NOT NULL DEFAULT '',
        items         TEXT NOT NULL DEFAULT '[]',
        amount        REAL NOT NULL,
        currency      TEXT NOT NULL DEFAULT 'INR',
        amount_source TEXT NOT NULL,
        order_id      TEXT NOT NULL DEFAULT '',
        subject       TEXT NOT NULL DEFAULT '',
        sender        TEXT NOT NULL DEFAULT '',
        message_id    TEXT NOT NULL DEFAULT '',
        mail_uid      INTEGER
    );
    CREATE INDEX idx_tx_paid_at ON transactions (paid_at);
    CREATE INDEX idx_tx_merchant ON transactions (merchant, paid_at);
    CREATE TABLE crawl_state (
        id    INTEGER PRIMARY KEY CHECK (id = 1),
        state TEXT NOT NULL
    );
    CREATE TABLE meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
)

COLUMNS = ("dedupe_key", "id", "paid_at", "merchant", "section", "vendor", "items", "amount",
           "currency", "amount_source", "order_id", "subject", "sender", "message_id", "mail_uid")
UPSERT = (f"INSERT OR REPLACE INTO transactions ({', '.join(COLUMNS)}) "
          f"VALUES ({', '.join('?' for _ in COLUMNS)})")


def open_user_database(path: str) -> SqliteDatabase:
    return SqliteDatabase(path, MIGRATIONS)


class SqliteTransactionRepository(TransactionRepository):
    """Rows live in SQLite; a copy is kept in memory so the dashboard never waits
    on disk. Duplicates are merged by the DedupePolicy, as with the CSV store."""

    def __init__(self, db: SqliteDatabase, dedupe: DedupePolicy):
        self._db = db
        self._dedupe = dedupe
        self._lock = threading.RLock()
        self._rows: Dict[Tuple, Transaction] = {}
        self._modified: Optional[datetime] = None
        self._load()

    @property
    def last_modified(self) -> Optional[datetime]:
        with self._lock:
            return self._modified

    def all(self) -> List[Transaction]:
        with self._lock:
            return sorted(self._rows.values(), key=lambda t: t.paid_at)

    def count(self) -> int:
        with self._lock:
            return len(self._rows)

    def upsert_many(self, transactions: Iterable[Transaction]) -> int:
        with self._lock:
            added, changed = 0, {}
            for tx in transactions:
                key = self._dedupe.key(tx)
                existing = changed.get(key) or self._rows.get(key)
                merged = tx if existing is None else self._dedupe.merge(existing, tx)
                if key not in self._rows and key not in changed:
                    added += 1
                if merged != existing:
                    changed[key] = merged
            if changed:
                with self._db.transaction() as conn:
                    conn.executemany(UPSERT, [_to_row(k, t) for k, t in changed.items()])
                    self._touch(conn)
                self._rows.update(changed)
            return added

    def replace_all(self, transactions: Iterable[Transaction]) -> None:
        with self._lock:
            rows: Dict[Tuple, Transaction] = {}
            for tx in transactions:
                key = self._dedupe.key(tx)
                rows[key] = tx if key not in rows else self._dedupe.merge(rows[key], tx)
            with self._db.transaction() as conn:
                conn.execute("DELETE FROM transactions")
                conn.executemany(UPSERT, [_to_row(k, t) for k, t in rows.items()])
                self._touch(conn)
            self._rows = rows

    def clear(self) -> None:
        self.replace_all([])

    # ---- internals
    def _touch(self, conn) -> None:
        self._modified = datetime.now()
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('modified', ?)",
                     (self._modified.strftime(DATE_FMT),))

    def _load(self) -> None:
        for row in self._db.query("SELECT * FROM transactions"):
            tx = _from_row(row)
            self._rows[self._dedupe.key(tx)] = tx
        meta = self._db.query("SELECT value FROM meta WHERE key = 'modified'")
        if meta:
            self._modified = datetime.strptime(meta[0]["value"], DATE_FMT)


class SqliteCrawlStateStore(CrawlStateStore):
    def __init__(self, db: SqliteDatabase):
        self._db = db

    def load(self) -> Optional[CrawlState]:
        rows = self._db.query("SELECT state FROM crawl_state WHERE id = 1")
        if not rows:
            return None
        try:
            data = json.loads(rows[0]["state"])
            known = {f.name for f in fields(CrawlState)}
            return CrawlState(**{k: v for k, v in data.items() if k in known})
        except (ValueError, TypeError):
            return None

    def save(self, state: CrawlState) -> None:
        with self._db.transaction() as conn:
            conn.execute("INSERT OR REPLACE INTO crawl_state (id, state) VALUES (1, ?)",
                         (json.dumps(asdict(state)),))


# ---------------------------------------------------------------- mapping

def _to_row(key: Tuple, tx: Transaction) -> tuple:
    items = [{"name": i.name, "quantity": i.quantity, "price": i.price} for i in tx.items]
    return (json.dumps(list(key)), tx.id, tx.paid_at.strftime(DATE_FMT), tx.merchant, tx.section,
            tx.vendor, json.dumps(items, ensure_ascii=False), round(tx.amount, 2), tx.currency,
            tx.amount_source.value, tx.order_id, tx.subject, tx.sender, tx.message_id, tx.mail_uid)


def _from_row(row) -> Transaction:
    items = tuple(Item(i["name"], i.get("quantity"), i.get("price")) for i in json.loads(row["items"]))
    return Transaction(
        paid_at=datetime.strptime(row["paid_at"], DATE_FMT), merchant=row["merchant"],
        section=row["section"], amount=row["amount"],
        amount_source=AmountSource(row["amount_source"]), currency=row["currency"],
        vendor=row["vendor"], items=items, order_id=row["order_id"], subject=row["subject"],
        sender=row["sender"], message_id=row["message_id"], mail_uid=row["mail_uid"],
    )
