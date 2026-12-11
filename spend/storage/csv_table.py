"""A small keyed table stored as a CSV file: thread-safe, rewritten atomically."""

from __future__ import annotations

import csv
import os
import threading
from typing import Callable, Dict, List, Optional, Sequence


class CsvTable:
    """Rows are plain dicts keyed by `key_column`. Every write rewrites the file via
    temp file + rename, so readers never see a half-written file."""

    def __init__(self, path: str, columns: Sequence[str], key_column: str,
                 file_mode: Optional[int] = None):
        self._path = path
        self._columns = tuple(columns)
        self._key = key_column
        self._file_mode = file_mode
        self._lock = threading.RLock()
        self._rows: Dict[str, Dict[str, str]] = {}
        self._load()

    def get(self, key: str) -> Optional[Dict[str, str]]:
        with self._lock:
            row = self._rows.get(key)
            return dict(row) if row else None

    def find(self, predicate: Callable[[Dict[str, str]], bool]) -> List[Dict[str, str]]:
        with self._lock:
            return [dict(r) for r in self._rows.values() if predicate(r)]

    def all(self) -> List[Dict[str, str]]:
        return self.find(lambda _: True)

    def put(self, row: Dict[str, str]) -> None:
        with self._lock:
            clean = {c: "" if row.get(c) is None else str(row.get(c)) for c in self._columns}
            self._rows[clean[self._key]] = clean
            self._flush()

    def delete_where(self, predicate: Callable[[Dict[str, str]], bool]) -> int:
        with self._lock:
            doomed = [k for k, r in self._rows.items() if predicate(r)]
            for key in doomed:
                del self._rows[key]
            if doomed:
                self._flush()
            return len(doomed)

    def delete(self, key: str) -> bool:
        return self.delete_where(lambda r: r[self._key] == key) > 0

    def _load(self) -> None:
        if not os.path.exists(self._path):
            return
        with open(self._path, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get(self._key):
                    self._rows[row[self._key]] = {c: row.get(c) or "" for c in self._columns}

    def _flush(self) -> None:
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=self._columns)
            writer.writeheader()
            writer.writerows(self._rows.values())
        if self._file_mode is not None:
            os.chmod(tmp, self._file_mode)
        os.replace(tmp, self._path)
