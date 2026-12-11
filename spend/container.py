"""Composition root: the only module that knows which implementations are used.

Every user logs in with their Gmail address + app password; each gets a private
workspace (transactions, crawl progress, background sync) read with that login.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from spend.auth.crypto import FernetCipher
from spend.auth.models import User
from spend.auth.repositories import UserRepository
from spend.auth.sqlite_repositories import (
    SqliteSessionRepository, SqliteUserRepository, open_app_database,
)
from spend.auth.service import AuthService
from spend.auth.user_credentials import StoredUserCredentials
from spend.config import CRAWL_STATE_FILE, TRANSACTIONS_FILE, Settings
from spend.domain.merchants import MerchantCatalog, default_catalog
from spend.mail.credentials import ImapCredentialVerifier
from spend.mail.decoder import MessageDecoder
from spend.mail.imap_auth import AppPasswordAuthenticator
from spend.mail.pdf import PypdfTextExtractor
from spend.mail.source import ImapMailSource, MailSource
from spend.parsing.amount import AmountExtractor
from spend.parsing.classifier import MerchantClassifier
from spend.parsing.filters import CandidateSelector, ReceiptSubjectPolicy, UnknownMerchantPolicy
from spend.parsing.order_id import OrderIdExtractor
from spend.parsing.profiles import ProfileRegistry
from spend.parsing.receipt_parser import ReceiptParser
from spend.parsing.vendor import VendorExtractor
from spend.storage.dedupe import OrderDedupePolicy
from spend.storage.migrations import relabel_legacy_others
from spend.storage.legacy_import import import_account_files, import_workspace_files
from spend.storage.repository import TransactionRepository
from spend.storage.sqlite_db import SqliteDatabase
from spend.storage.sqlite_repository import (
    SqliteCrawlStateStore, SqliteTransactionRepository, open_user_database,
)
from spend.sync.crawler import MailboxCrawler
from spend.sync.service import SyncService
from spend.sync.status import StatusBoard


@dataclass
class Workspace:
    """One user's data and background sync."""

    user_id: str
    repository: TransactionRepository
    sync: SyncService
    db: Optional[SqliteDatabase] = None

    def close(self) -> None:
        self.sync.stop()
        if self.db is not None:
            self.db.close()


class WorkspaceRegistry:
    """Creates each user's workspace on first use and keeps it for the app's lifetime."""

    def __init__(self, factory: Callable[[User], Workspace]):
        self._factory = factory
        self._lock = threading.Lock()
        self._workspaces: Dict[str, Workspace] = {}

    def for_user(self, user: User) -> Workspace:
        with self._lock:
            workspace = self._workspaces.get(user.id)
            if workspace is None:
                workspace = self._workspaces[user.id] = self._factory(user)
            return workspace

    def start(self, user: User) -> Workspace:
        workspace = self.for_user(user)
        workspace.sync.start()
        return workspace

    def stop_all(self) -> None:
        with self._lock:
            for workspace in self._workspaces.values():
                workspace.close()


@dataclass
class AppContainer:
    settings: Settings
    catalog: MerchantCatalog
    workspaces: WorkspaceRegistry
    auth: AuthService
    users: UserRepository

    def users_to_sync(self) -> List[User]:
        return [u for u in self.users.all() if u.app_password_enc]


# ---------------------------------------------------------------- builders

def build_parser(catalog: MerchantCatalog, include_unknown: bool) -> ReceiptParser:
    return ReceiptParser(
        classifier=MerchantClassifier(catalog),
        subject_policy=ReceiptSubjectPolicy(),
        amounts=AmountExtractor(),
        order_ids=OrderIdExtractor(),
        vendors=VendorExtractor(),
        profiles=ProfileRegistry(),
        unknown_policy=UnknownMerchantPolicy(),
        include_unknown_merchants=include_unknown,
    )


def build_workspace(settings: Settings, user_id: str, source: MailSource,
                    catalog: Optional[MerchantCatalog] = None) -> Workspace:
    catalog = catalog or default_catalog()
    directory = settings.workspace_dir(user_id)
    db = open_user_database(settings.user_db(user_id))
    repository = SqliteTransactionRepository(db, OrderDedupePolicy())
    state_store = SqliteCrawlStateStore(db)
    import_workspace_files(directory, repository, state_store)   # old CSV/JSON, once
    relabel_legacy_others(repository)
    status = StatusBoard()
    crawler = MailboxCrawler(
        source=source,
        decoder=MessageDecoder(PypdfTextExtractor()),
        selector=CandidateSelector(MerchantClassifier(catalog), ReceiptSubjectPolicy(),
                                   UnknownMerchantPolicy(), settings.include_unknown_merchants),
        parser=build_parser(catalog, settings.include_unknown_merchants),
        repository=repository,
        state_store=state_store,
        since=settings.since,
        header_batch=settings.header_batch,
        log=status.post,
    )
    sync = SyncService(crawler, repository, status, backfill_pause=settings.backfill_pause,
                       idle_every=settings.idle_check_every, error_retry=settings.error_retry)
    return Workspace(user_id, repository, sync, db)


def adopt_previous_data(settings: Settings, user: User) -> None:
    """The dashboard used to keep one mailbox's data directly in data/. On that
    mailbox's first login, copy it into the user's workspace so the mailbox is
    not read again from scratch."""
    target = settings.workspace_dir(user.id)
    previous_state = os.path.join(settings.data_dir, CRAWL_STATE_FILE)
    if (os.path.exists(settings.user_db(user.id)) or os.path.exists(os.path.join(target, TRANSACTIONS_FILE))
            or not os.path.exists(previous_state)):
        return
    try:
        with open(previous_state, "r", encoding="utf-8") as fh:
            account = json.load(fh).get("account", "")
    except (OSError, ValueError):
        return
    if not account or account.lower() != user.email.lower():
        return
    os.makedirs(target, exist_ok=True)
    for name in (TRANSACTIONS_FILE, CRAWL_STATE_FILE):
        source = os.path.join(settings.data_dir, name)
        if os.path.exists(source):
            shutil.copy2(source, os.path.join(target, name))


def build_app(settings: Settings) -> AppContainer:
    catalog = default_catalog()
    cipher = FernetCipher.from_key_file(settings.secret_key_file)
    app_db = open_app_database(settings.app_db)
    users, sessions = SqliteUserRepository(app_db), SqliteSessionRepository(app_db)
    import_account_files(settings.data_dir, users, sessions)    # old CSV files, once
    auth = AuthService(ImapCredentialVerifier(), users, sessions, cipher,
                       allowed_emails=settings.allowed_emails)

    def workspace_for(user: User) -> Workspace:
        adopt_previous_data(settings, user)
        login = AppPasswordAuthenticator(StoredUserCredentials(user.id, users, cipher))
        source = ImapMailSource(login, body_batch=settings.body_batch)
        return build_workspace(settings, user.id, source, catalog)

    return AppContainer(settings, catalog, WorkspaceRegistry(workspace_for), auth, users)
