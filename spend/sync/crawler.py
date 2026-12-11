"""Reads the mailbox in batches and stores every receipt it finds.

  1. New mail first: anything with a UID above `top_uid`.
  2. Backfill: walks backwards from the newest email to the oldest one in
     scope (`floor_uid`), one batch per call, so recent data shows up first.

Only headers are read for every email; the full email (with PDFs) is
downloaded only when the header looks like a receipt.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, List, Optional, Sequence, Tuple

from spend.domain.models import Transaction
from spend.mail.decoder import MessageDecoder
from spend.mail.source import MailboxInfo, MailSource
from spend.parsing.filters import CandidateSelector
from spend.parsing.receipt_parser import ReceiptParser
from spend.storage.crawl_state import CrawlState, CrawlStateStore
from spend.storage.repository import TransactionRepository

# Bump whenever parsing rules change: the next start re-reads the whole mailbox.
PARSER_VERSION = 3


@dataclass(frozen=True)
class SyncProgress:
    account: str
    done: bool
    percent: int
    emails_read: int
    last_new_check: str


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class MailboxCrawler:
    """Not thread-safe: call it from one thread (see SyncService)."""

    def __init__(self, source: MailSource, decoder: MessageDecoder, selector: CandidateSelector,
                 parser: ReceiptParser, repository: TransactionRepository,
                 state_store: CrawlStateStore, since: Optional[date] = None,
                 header_batch: int = 500, log: Callable[[str], None] = lambda _: None):
        self._source = source
        self._decoder = decoder
        self._selector = selector
        self._parser = parser
        self._repo = repository
        self._store = state_store
        self._since = since
        self._header_batch = header_batch
        self._log = log
        self._state: CrawlState = state_store.load() or CrawlState()
        self._uids: List[int] = []    # every UID in scope, ascending (backfill index)

    # ---- public API
    def check_new_mail(self) -> Tuple[int, bool]:
        """Read mail that arrived since the last check.
        Returns (new transactions, whether more new mail is waiting)."""
        self._ensure_session()
        uids = self._source.uids_above(self._state.top_uid)
        added = 0
        if uids:
            batch = uids[:self._header_batch]
            added = self._process(batch)
            self._state.top_uid = batch[-1]
        self._state.last_new_check = _now()
        self._store.save(self._state)
        return added, len(uids) > self._header_batch

    def backfill_step(self) -> bool:
        """Read the next batch of older mail. Returns True while more remains."""
        self._ensure_session()
        state = self._state
        if state.done:
            return False
        end = bisect.bisect_left(self._uids, state.cursor)
        batch = self._uids[max(0, end - self._header_batch):end]
        batch = [u for u in batch if u >= state.floor_uid]
        if batch:
            self._process(batch)
            state.cursor = batch[0]
        if not batch or state.cursor <= state.floor_uid:
            state.done = True
            state.finished = _now()
            self._log(f"Mailbox fully read — {self._repo.count()} transactions")
        self._store.save(state)
        return not state.done

    def progress(self) -> SyncProgress:
        s = self._state
        percent = s.percent if s.start_uid else 0
        return SyncProgress(s.account, s.done, percent, s.emails_read, s.last_new_check)

    def reset(self) -> None:
        """Forget progress and stored transactions; the next call starts over."""
        self._state = CrawlState()
        self._uids = []
        self._store.save(self._state)

    def close(self) -> None:
        self._source.close()

    # ---- internals
    def _ensure_session(self) -> None:
        info = self._source.open()
        wanted = self._identity(info)
        if not self._state.same_identity(wanted) or not self._state.started:
            self._start_crawl(wanted)
        elif not self._uids:
            self._uids = self._source.search_uids(self._since)

    def _identity(self, info: MailboxInfo) -> CrawlState:
        return CrawlState(account=info.account, folder=info.folder, uidvalidity=info.uidvalidity,
                          parser_version=PARSER_VERSION,
                          since=self._since.isoformat() if self._since else "")

    def _start_crawl(self, identity: CrawlState) -> None:
        self._log("Starting a fresh read of the mailbox…")
        self._repo.clear()
        self._uids = self._source.search_uids(self._since)
        top = self._uids[-1] if self._uids else 0
        identity.floor_uid = self._uids[0] if self._uids else 1
        identity.start_uid = top
        identity.top_uid = top
        identity.cursor = top + 1
        identity.done = not self._uids
        identity.started = _now()
        self._state = identity
        self._store.save(identity)

    def _process(self, uids: Sequence[int]) -> int:
        headers = self._source.fetch_headers(uids)
        wanted = [h.uid for h in headers if self._selector.is_candidate(h)]
        transactions: List[Transaction] = []
        if wanted:
            for uid, raw in self._source.fetch_raw(wanted).items():
                tx = self._parser.parse(self._decoder.decode(uid, raw))
                if tx is not None:
                    transactions.append(tx)
        self._state.emails_read += len(headers)
        return self._repo.upsert_many(transactions)
