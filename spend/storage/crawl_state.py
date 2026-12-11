"""Crawler progress, saved after every batch so a restart resumes where it stopped."""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, fields
from typing import Optional


@dataclass
class CrawlState:
    # identity: if any of these change, the saved progress is discarded
    account: str = ""
    folder: str = ""
    uidvalidity: Optional[int] = None
    parser_version: int = 0
    since: str = ""              # "" = whole mailbox
    # progress
    floor_uid: int = 0           # oldest UID to read
    start_uid: int = 0           # newest UID when the crawl started
    cursor: int = 0              # backfill reads UIDs below this
    top_uid: int = 0             # new-mail check reads UIDs above this
    done: bool = False
    emails_read: int = 0
    started: str = ""
    finished: str = ""
    last_new_check: str = ""

    def same_identity(self, other: "CrawlState") -> bool:
        keys = ("account", "folder", "uidvalidity", "parser_version", "since")
        return all(getattr(self, k) == getattr(other, k) for k in keys)

    @property
    def percent(self) -> int:
        if self.done:
            return 100
        span = max(1, self.start_uid + 1 - self.floor_uid)
        return max(0, min(99, int((self.start_uid + 1 - self.cursor) * 100 / span)))


class CrawlStateStore(ABC):
    @abstractmethod
    def load(self) -> Optional[CrawlState]:
        ...

    @abstractmethod
    def save(self, state: CrawlState) -> None:
        ...


class JsonCrawlStateStore(CrawlStateStore):
    def __init__(self, path: str):
        self._path = path

    def load(self) -> Optional[CrawlState]:
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        known = {f.name for f in fields(CrawlState)}
        return CrawlState(**{k: v for k, v in data.items() if k in known})

    def save(self, state: CrawlState) -> None:
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(state), fh, indent=2)
        os.replace(tmp, self._path)
