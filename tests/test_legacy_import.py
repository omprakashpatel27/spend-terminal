import os
import tempfile
import unittest
from datetime import datetime, timedelta

from spend.auth.models import Session, User
from spend.auth.repositories import CsvSessionRepository, CsvUserRepository
from spend.auth.sqlite_repositories import (
    SqliteSessionRepository, SqliteUserRepository, open_app_database,
)
from spend.storage.crawl_state import CrawlState, JsonCrawlStateStore
from spend.storage.dedupe import OrderDedupePolicy
from spend.storage.legacy_import import import_account_files, import_workspace_files
from spend.storage.repository import CsvTransactionRepository
from spend.storage.sqlite_repository import (
    SqliteCrawlStateStore, SqliteTransactionRepository, open_user_database,
)
from tests.test_storage import tx

NOW = datetime(2026, 12, 12, 12, 0)


class LegacyImportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.d = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def test_workspace_files_move_into_sqlite_once(self):
        CsvTransactionRepository(os.path.join(self.d, "transactions.csv"), OrderDedupePolicy()) \
            .upsert_many([tx(order_id="OD1"), tx(order_id="OD2")])
        JsonCrawlStateStore(os.path.join(self.d, "crawl_state.json")).save(
            CrawlState(account="me@example.com", cursor=5, done=True))

        db = open_user_database(os.path.join(self.d, "spend.db"))
        repo, state = SqliteTransactionRepository(db, OrderDedupePolicy()), SqliteCrawlStateStore(db)
        self.assertEqual(import_workspace_files(self.d, repo, state), 2)
        self.assertEqual(repo.count(), 2)
        self.assertEqual(state.load().account, "me@example.com")
        self.assertTrue(os.path.exists(os.path.join(self.d, "transactions.csv.imported")))
        self.assertFalse(os.path.exists(os.path.join(self.d, "transactions.csv")))
        self.assertEqual(import_workspace_files(self.d, repo, state), 0)   # nothing left to do
        db.close()

    def test_account_files_move_into_sqlite_and_expired_sessions_are_dropped(self):
        CsvUserRepository(os.path.join(self.d, "users.csv")).save(
            User(id="u1", email="me@example.com", app_password_enc="enc", created_at=NOW))
        legacy_sessions = CsvSessionRepository(os.path.join(self.d, "sessions.csv"))
        legacy_sessions.save(Session("live", "u1", NOW, NOW + timedelta(days=5), NOW))
        legacy_sessions.save(Session("old", "u1", NOW, NOW - timedelta(days=1), NOW))

        db = open_app_database(os.path.join(self.d, "app.db"))
        users, sessions = SqliteUserRepository(db), SqliteSessionRepository(db)
        self.assertEqual(import_account_files(self.d, users, sessions, clock=lambda: NOW), 1)
        self.assertEqual(users.by_email("ME@example.com").app_password_enc, "enc")
        self.assertIsNotNone(sessions.get("live"))
        self.assertIsNone(sessions.get("old"))
        self.assertTrue(os.path.exists(os.path.join(self.d, "users.csv.imported")))
        db.close()


if __name__ == "__main__":
    unittest.main()
