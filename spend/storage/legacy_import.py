"""One-time move from the old CSV/JSON files into SQLite.

Runs on start-up. Only imports into an empty database, then renames each old
file to "<name>.imported" so it is never read again (delete those once happy).
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Callable

from spend.auth.repositories import (
    CsvSessionRepository, CsvUserRepository, SessionRepository, UserRepository,
)
from spend.storage.crawl_state import CrawlStateStore, JsonCrawlStateStore
from spend.storage.dedupe import OrderDedupePolicy
from spend.storage.repository import CsvTransactionRepository, TransactionRepository

LEGACY_TRANSACTIONS = "transactions.csv"
LEGACY_CRAWL_STATE = "crawl_state.json"
LEGACY_USERS = "users.csv"
LEGACY_SESSIONS = "sessions.csv"
IMPORTED_SUFFIX = ".imported"


def import_workspace_files(directory: str, repository: TransactionRepository,
                           state_store: CrawlStateStore) -> int:
    """transactions.csv + crawl_state.json -> spend.db. Returns rows imported."""
    imported = 0
    csv_path = os.path.join(directory, LEGACY_TRANSACTIONS)
    if os.path.exists(csv_path) and repository.count() == 0:
        rows = CsvTransactionRepository(csv_path, OrderDedupePolicy()).all()
        repository.replace_all(rows)
        imported = len(rows)
        _retire(csv_path)

    state_path = os.path.join(directory, LEGACY_CRAWL_STATE)
    if os.path.exists(state_path) and state_store.load() is None:
        state = JsonCrawlStateStore(state_path).load()
        if state is not None:
            state_store.save(state)
        _retire(state_path)
    return imported


def import_account_files(data_dir: str, users: UserRepository, sessions: SessionRepository,
                         clock: Callable[[], datetime] = datetime.now) -> int:
    """users.csv + sessions.csv -> app.db. Returns users imported."""
    imported = 0
    users_path = os.path.join(data_dir, LEGACY_USERS)
    if os.path.exists(users_path) and not users.all():
        for user in CsvUserRepository(users_path).all():
            users.save(user)
            imported += 1
        _retire(users_path)

    sessions_path = os.path.join(data_dir, LEGACY_SESSIONS)
    if os.path.exists(sessions_path):
        now = clock()
        for session in CsvSessionRepository(sessions_path).all():
            if session.expires_at > now and users.get(session.user_id):
                sessions.save(session)
        _retire(sessions_path)
    return imported


def _retire(path: str) -> None:
    os.replace(path, path + IMPORTED_SUFFIX)
