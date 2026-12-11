"""Runs the crawler on a background thread and exposes its status to the web app."""

from __future__ import annotations

import threading
from dataclasses import asdict
from typing import Dict

from spend.storage.repository import TransactionRepository
from spend.sync.crawler import MailboxCrawler
from spend.sync.status import StatusBoard


class SyncService:
    """Loop: new mail first (what Refresh waits for), then one batch of older mail.
    After the backfill is done it only checks for new mail every `idle_every` seconds."""

    def __init__(self, crawler: MailboxCrawler, repository: TransactionRepository,
                 status: StatusBoard, backfill_pause: float = 1.0, idle_every: float = 60.0,
                 error_retry: float = 30.0):
        self._crawler = crawler
        self._repo = repository
        self._backfill_pause = backfill_pause
        self._idle_every = idle_every
        self._error_retry = error_retry
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._error = None
        self._status = status
        status.post(f"{repository.count()} transactions stored")
        self._refresh_seq = 0
        self._refresh_done = 0
        self._full_requested = False

    # ---- control
    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._run, name="mail-sync", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        """Ask the worker to finish its current batch and wait for it to exit."""
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def refresh(self, full: bool = False) -> int:
        """Check new mail now; full=True re-reads the whole mailbox. Returns a ticket."""
        with self._lock:
            self._refresh_seq += 1
            self._full_requested = self._full_requested or full
            ticket = self._refresh_seq
        self.start()
        self._wake.set()
        return ticket

    def snapshot(self) -> Dict:
        modified = self._repo.last_modified
        with self._lock:
            return {
                "status": "error" if self._error and not self._repo.count() else "ready",
                "generated": modified.strftime("%Y-%m-%d %H:%M:%S") if modified else None,
                "error": self._error,
                "progress": self._status.message,
                "records": self._repo.count(),
                "sync": asdict(self._crawler.progress()),
                "refresh_seq": self._refresh_seq,
                "refresh_done": self._refresh_done,
            }

    # ---- worker
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._cycle()
            except Exception as exc:   # network / IMAP errors: report and retry
                self._crawler.close()
                with self._lock:
                    self._error = str(exc)
                    self._refresh_done = self._refresh_seq
                self._status.post(f"Gmail error, retrying in {self._error_retry:.0f}s: {exc}")
                self._sleep(self._error_retry)
        self._crawler.close()

    def _cycle(self) -> None:
        with self._lock:
            full, self._full_requested = self._full_requested, False
            ticket = self._refresh_seq
        if full:
            self._crawler.reset()

        added, more_new = self._crawler.check_new_mail()
        self._after_batch(ticket=ticket, message=f"{added} new transactions" if added else None)
        if more_new:
            return

        more_old = self._crawler.backfill_step()
        progress = self._crawler.progress()
        if more_old:
            self._after_batch(message=f"Reading mailbox… {progress.percent}% "
                                      f"({progress.emails_read:,} emails checked)")
            self._sleep(self._backfill_pause)
        else:
            self._after_batch(message=f"Up to date — {self._repo.count()} transactions")
            self._sleep(self._idle_every)

    def _after_batch(self, ticket: int = 0, message: str = None) -> None:
        with self._lock:
            self._error = None
            if ticket:
                self._refresh_done = max(self._refresh_done, ticket)
        if message:
            self._status.post(message)

    def _sleep(self, seconds: float) -> None:
        if self._stop.is_set():
            return
        self._wake.wait(seconds)
        self._wake.clear()
