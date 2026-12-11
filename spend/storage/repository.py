"""Transaction storage. The rest of the app depends on TransactionRepository only,
so the CSV file can later be replaced by SQLite/Postgres without other changes."""

from __future__ import annotations

import csv
import os
import re
import threading
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from spend.domain.models import AmountSource, Item, Transaction
from spend.storage.dedupe import DedupePolicy

DATE_FMT = "%Y-%m-%d %H:%M:%S"


class TransactionRepository(ABC):
    @abstractmethod
    def all(self) -> List[Transaction]:
        """Every stored transaction, oldest first."""

    @abstractmethod
    def upsert_many(self, transactions: Iterable[Transaction]) -> int:
        """Store transactions, merging duplicates. Returns how many are new."""

    @abstractmethod
    def clear(self) -> None:
        ...

    @abstractmethod
    def replace_all(self, transactions: Iterable[Transaction]) -> None:
        """Swap the whole table in one write (used by data migrations)."""

    def count(self) -> int:
        return len(self.all())

    @property
    @abstractmethod
    def last_modified(self) -> Optional[datetime]:
        """When the stored data last changed (None if never)."""


class TransactionCsvMapper:
    """Transaction <-> CSV row. Items are stored human-readable:
    '2 x RiteBite Protein Bar @ 158 | 1 x Banana @ 34'."""

    COLUMNS = (
        "id", "paid_at", "merchant", "section", "vendor", "items", "amount", "currency",
        "amount_source", "order_id", "subject", "sender", "message_id", "mail_uid",
    )
    ITEM_SEP = " | "
    ITEM_RE = re.compile(r"^(?:(?P<qty>[\d.]+) x )?(?P<name>.+?)(?: @ (?P<price>[\d.]+))?$")

    def to_row(self, tx: Transaction) -> Dict[str, str]:
        return {
            "id": tx.id,
            "paid_at": tx.paid_at.strftime(DATE_FMT),
            "merchant": tx.merchant,
            "section": tx.section,
            "vendor": tx.vendor,
            "items": self.ITEM_SEP.join(self._item_text(i) for i in tx.items),
            "amount": f"{tx.amount:.2f}",
            "currency": tx.currency,
            "amount_source": tx.amount_source.value,
            "order_id": tx.order_id,
            "subject": tx.subject,
            "sender": tx.sender,
            "message_id": tx.message_id,
            "mail_uid": "" if tx.mail_uid is None else str(tx.mail_uid),
        }

    def from_row(self, row: Dict[str, str]) -> Transaction:
        return Transaction(
            paid_at=datetime.strptime(row["paid_at"], DATE_FMT),
            merchant=row["merchant"],
            section=row.get("section", ""),
            amount=float(row["amount"]),
            amount_source=AmountSource(row["amount_source"]),
            currency=row.get("currency") or "INR",
            vendor=row.get("vendor", ""),
            items=self._parse_items(row.get("items", "")),
            order_id=row.get("order_id", ""),
            subject=row.get("subject", ""),
            sender=row.get("sender", ""),
            message_id=row.get("message_id", ""),
            mail_uid=int(row["mail_uid"]) if row.get("mail_uid") else None,
        )

    @staticmethod
    def _fmt(value: float) -> str:
        return f"{value:g}" if value == int(value) else f"{value:.2f}"

    def _item_text(self, item: Item) -> str:
        text = item.name.replace("|", "/")
        if item.quantity is not None:
            text = f"{self._fmt(item.quantity)} x {text}"
        if item.price is not None:
            text = f"{text} @ {self._fmt(item.price)}"
        return text

    def _parse_items(self, text: str) -> Tuple[Item, ...]:
        items = []
        for chunk in filter(None, (text or "").split(self.ITEM_SEP)):
            match = self.ITEM_RE.match(chunk.strip())
            if match:
                items.append(Item(
                    match["name"],
                    float(match["qty"]) if match["qty"] else None,
                    float(match["price"]) if match["price"] else None,
                ))
        return tuple(items)


class CsvTransactionRepository(TransactionRepository):
    """A CSV file used as the database. Thread-safe; rewritten atomically
    (temp file + rename) so a crash never leaves a half-written file."""

    def __init__(self, path: str, dedupe: DedupePolicy,
                 mapper: Optional[TransactionCsvMapper] = None):
        self._path = path
        self._dedupe = dedupe
        self._mapper = mapper or TransactionCsvMapper()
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
            added = changed = 0
            for tx in transactions:
                key = self._dedupe.key(tx)
                existing = self._rows.get(key)
                merged = tx if existing is None else self._dedupe.merge(existing, tx)
                if existing is None:
                    added += 1
                if merged != existing:
                    self._rows[key] = merged
                    changed += 1
            if changed:
                self._flush()
            return added

    def replace_all(self, transactions: Iterable[Transaction]) -> None:
        with self._lock:
            self._rows = {}
            for tx in transactions:
                key = self._dedupe.key(tx)
                existing = self._rows.get(key)
                self._rows[key] = tx if existing is None else self._dedupe.merge(existing, tx)
            self._flush()

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()
            self._flush()

    # ---- file I/O
    def _load(self) -> None:
        if not os.path.exists(self._path):
            return
        self._modified = datetime.fromtimestamp(os.path.getmtime(self._path))
        with open(self._path, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    tx = self._mapper.from_row(row)
                except (KeyError, ValueError):
                    continue
                key = self._dedupe.key(tx)
                existing = self._rows.get(key)
                self._rows[key] = tx if existing is None else self._dedupe.merge(existing, tx)

    def _flush(self) -> None:
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=self._mapper.COLUMNS)
            writer.writeheader()
            for tx in sorted(self._rows.values(), key=lambda t: t.paid_at):
                writer.writerow(self._mapper.to_row(tx))
        os.replace(tmp, self._path)
        self._modified = datetime.now()
