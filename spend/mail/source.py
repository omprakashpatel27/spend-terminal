"""Mailbox access. The crawler depends only on MailSource, never on imaplib."""

from __future__ import annotations

import email
import imaplib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Sequence

from spend.domain.models import MailHeader
from spend.mail.imap_auth import ImapAuthenticator
from spend.mail.decoder import decode_header_value


@dataclass(frozen=True)
class MailboxInfo:
    """Identity of an opened mailbox. If it changes, saved UIDs are meaningless."""

    account: str
    folder: str
    uidvalidity: Optional[int]


class MailSourceError(RuntimeError):
    pass


class MailSource(ABC):
    @abstractmethod
    def open(self) -> MailboxInfo:
        """Connect (or reuse a live connection) and return the mailbox identity."""

    @abstractmethod
    def close(self) -> None:
        ...

    @abstractmethod
    def search_uids(self, since: Optional[date] = None) -> List[int]:
        """All UIDs in ascending order, optionally only mail received on/after `since`."""

    @abstractmethod
    def uids_above(self, uid: int) -> List[int]:
        ...

    @abstractmethod
    def fetch_headers(self, uids: Sequence[int]) -> List[MailHeader]:
        ...

    @abstractmethod
    def fetch_raw(self, uids: Sequence[int]) -> Dict[int, bytes]:
        ...


class ImapMailSource(MailSource):
    """Read-only IMAP access (Gmail's All Mail folder, else INBOX)."""

    FOLDERS = ("[Gmail]/All Mail", "INBOX")
    HEADER_FIELDS = "(BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])"
    PDF_IN_STRUCTURE = re.compile(r'"application" "(?:pdf|x-pdf)"|\.pdf"', re.I)

    def __init__(self, authenticator: ImapAuthenticator, body_batch: int = 15,
                 timeout: int = 60, folders: Sequence[str] = FOLDERS):
        self._authenticator = authenticator
        self._body_batch = body_batch
        self._timeout = timeout
        self._folders = tuple(folders)
        self._conn: Optional[imaplib.IMAP4_SSL] = None
        self._info: Optional[MailboxInfo] = None

    # ---- connection
    def open(self) -> MailboxInfo:
        if self._conn is not None and self._alive():
            return self._info  # type: ignore[return-value]
        self.close()
        conn, account = self._authenticator.connect(self._timeout)
        for folder in self._folders:
            quoted = f'"{folder}"' if " " in folder or folder.startswith("[") else folder
            try:
                typ, _ = conn.select(quoted, readonly=True)
            except imaplib.IMAP4.error:
                continue
            if typ == "OK":
                self._conn = conn
                self._info = MailboxInfo(account, folder, self._uidvalidity(conn))
                return self._info
        conn.logout()
        raise MailSourceError("Could not open a mailbox folder.")

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.logout()
            except Exception:
                pass
        self._conn = None
        self._info = None

    def _alive(self) -> bool:
        try:
            return self._conn.noop()[0] == "OK"  # type: ignore[union-attr]
        except Exception:
            return False

    @staticmethod
    def _uidvalidity(conn) -> Optional[int]:
        try:
            _, resp = conn.response("UIDVALIDITY")
            return int(resp[0]) if resp and resp[0] else None
        except (TypeError, ValueError):
            return None

    @property
    def _c(self) -> imaplib.IMAP4_SSL:
        if self._conn is None:
            raise MailSourceError("Mail source is not open.")
        return self._conn

    # ---- queries
    def search_uids(self, since: Optional[date] = None) -> List[int]:
        criteria = f'SINCE {since.strftime("%d-%b-%Y")}' if since else "ALL"
        return self._search(criteria)

    def uids_above(self, uid: int) -> List[int]:
        # "UID n:*" always returns the highest UID, even when it is below n.
        return [u for u in self._search(f"UID {uid + 1}:*") if u > uid]

    def _search(self, criteria: str) -> List[int]:
        typ, data = self._c.uid("search", None, criteria)
        if typ != "OK" or not data or not data[0]:
            return []
        return sorted(int(u) for u in data[0].split())

    def fetch_headers(self, uids: Sequence[int]) -> List[MailHeader]:
        if not uids:
            return []
        typ, data = self._c.uid("fetch", self._uid_set(uids), self.HEADER_FIELDS)
        if typ != "OK":
            return []
        headers = []
        for item in data or []:
            if not isinstance(item, tuple) or len(item) < 2:
                continue
            meta = item[0].decode("utf-8", "ignore")
            match = re.search(r"UID (\d+)", meta)
            if not match:
                continue
            msg = email.message_from_bytes(item[1])
            headers.append(MailHeader(
                uid=int(match.group(1)),
                subject=decode_header_value(msg.get("Subject")),
                sender=decode_header_value(msg.get("From")),
                has_pdf=bool(self.PDF_IN_STRUCTURE.search(meta)),
            ))
        return headers

    def fetch_raw(self, uids: Sequence[int]) -> Dict[int, bytes]:
        result: Dict[int, bytes] = {}
        for start in range(0, len(uids), self._body_batch):
            chunk = list(uids[start:start + self._body_batch])
            typ, data = self._c.uid("fetch", ",".join(map(str, chunk)), "(BODY.PEEK[])")
            if typ != "OK":
                continue
            for item in data or []:
                if isinstance(item, tuple) and len(item) >= 2:
                    match = re.search(r"UID (\d+)", item[0].decode("utf-8", "ignore"))
                    if match:
                        result[int(match.group(1))] = item[1]
        return result

    @staticmethod
    def _uid_set(uids: Sequence[int]) -> str:
        """Contiguous runs become ranges, e.g. [1,2,3,7] -> '1:3,7'."""
        ordered = sorted(set(uids))
        runs, start, prev = [], ordered[0], ordered[0]
        for uid in ordered[1:]:
            if uid != prev + 1:
                runs.append(f"{start}:{prev}" if start != prev else str(start))
                start = uid
            prev = uid
        runs.append(f"{start}:{prev}" if start != prev else str(start))
        return ",".join(runs)
