import csv
import os
import stat
import tempfile
import unittest
from datetime import datetime

from spend.domain.models import AmountSource, Item, Transaction
from spend.storage.crawl_state import CrawlState, JsonCrawlStateStore
from spend.storage.dedupe import OrderDedupePolicy
from spend.storage.repository import CsvTransactionRepository
from spend.storage.sqlite_repository import (
    SqliteCrawlStateStore, SqliteTransactionRepository, open_user_database,
)


def tx(**overrides):
    base = dict(paid_at=datetime(2025, 3, 1, 12, 30), merchant="Flipkart", section="Shopping",
                amount=649.0, amount_source=AmountSource.TOTAL_LABEL, order_id="OD1",
                items=(Item("Silk Sari", 1, 649),), message_id="<a@test>", mail_uid=10)
    base.update(overrides)
    return Transaction(**base)


class RepositoryContract:
    """Behaviour every TransactionRepository must have; mixed into one test per store."""

    def test_round_trip(self):
        original = tx(vendor="Seller, Inc", items=(Item("A | B", 2, 10.5), Item("Plain")))
        self.repo().upsert_many([original])
        loaded = self.repo().all()
        self.assertEqual(len(loaded), 1)
        self.assertEqual([i.name for i in loaded[0].items][1], "Plain")
        self.assertEqual(loaded[0].items[0].quantity, 2)
        self.assertEqual(loaded[0].items[0].price, 10.5)
        self.assertEqual(loaded[0].vendor, "Seller, Inc")
        self.assertEqual(loaded[0].amount_source, AmountSource.TOTAL_LABEL)

    def test_same_order_is_merged_keeping_best_amount_and_earliest_time(self):
        confirmation = tx(amount=15798, amount_source=AmountSource.PAID_LABEL,
                          paid_at=datetime(2019, 8, 10, 9, 0), message_id="<c@test>")
        addon_invoice = tx(amount=799, amount_source=AmountSource.INVOICE_PDF, items=(),
                           vendor="Seller X", paid_at=datetime(2019, 8, 14, 9, 0), message_id="<i@test>")
        repo = self.repo()
        self.assertEqual(repo.upsert_many([addon_invoice]), 1)
        self.assertEqual(repo.upsert_many([confirmation]), 0)
        [kept] = repo.all()
        self.assertEqual(kept.amount, 15798)
        self.assertEqual(kept.paid_at, datetime(2019, 8, 10, 9, 0))
        self.assertEqual(kept.vendor, "Seller X")

    def test_different_orders_are_kept(self):
        repo = self.repo()
        repo.upsert_many([tx(order_id="OD1"), tx(order_id="OD2"), tx(order_id="", amount=50)])
        self.assertEqual(repo.count(), 3)

    def test_clear(self):
        repo = self.repo()
        repo.upsert_many([tx()])
        repo.clear()
        self.assertEqual(self.repo().count(), 0)

    def test_replace_all(self):
        repo = self.repo()
        repo.upsert_many([tx(order_id="OD1"), tx(order_id="OD2")])
        repo.replace_all([tx(order_id="OD3", merchant="Amazon")])
        self.assertEqual([(t.merchant, t.order_id) for t in self.repo().all()], [("Amazon", "OD3")])


class CsvRepositoryTest(RepositoryContract, unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "transactions.csv")

    def tearDown(self):
        self.dir.cleanup()

    def repo(self):
        return CsvTransactionRepository(self.path, OrderDedupePolicy())

    def test_csv_is_human_readable(self):
        self.repo().upsert_many([tx()])
        with open(self.path, encoding="utf-8") as fh:
            row = next(csv.DictReader(fh))
        self.assertEqual(row["items"], "1 x Silk Sari @ 649")
        self.assertEqual(row["paid_at"], "2025-03-01 12:30:00")


class SqliteRepositoryTest(RepositoryContract, unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "user", "spend.db")
        self.dbs = []

    def tearDown(self):
        for db in self.dbs:
            db.close()
        self.dir.cleanup()

    def repo(self):
        db = open_user_database(self.path)    # a fresh connection each time: proves it persisted
        self.dbs.append(db)
        return SqliteTransactionRepository(db, OrderDedupePolicy())

    def test_item_names_keep_pipes_and_database_is_private(self):
        self.repo().upsert_many([tx(items=(Item("A | B", 2, 10.5),))])
        self.assertEqual(self.repo().all()[0].items[0].name, "A | B")   # no CSV escaping needed
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.path)).st_mode), 0o700)

    def test_failed_write_changes_nothing(self):
        repo = self.repo()
        repo.upsert_many([tx(order_id="OD1")])
        with self.assertRaises(RuntimeError):
            with self.dbs[-1].transaction() as conn:
                conn.execute("DELETE FROM transactions")
                raise RuntimeError("crash mid-write")
        self.assertEqual(self.repo().count(), 1)


class CrawlStateStoreTest(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as d:
            store = JsonCrawlStateStore(os.path.join(d, "state.json"))
            self.assertIsNone(store.load())
            store.save(CrawlState(account="me", cursor=42, done=True))
            loaded = store.load()
            self.assertEqual((loaded.account, loaded.cursor, loaded.done), ("me", 42, True))


if __name__ == "__main__":
    unittest.main()


class SqliteCrawlStateStoreTest(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as d:
            db = open_user_database(os.path.join(d, "spend.db"))
            store = SqliteCrawlStateStore(db)
            self.assertIsNone(store.load())
            store.save(CrawlState(account="me", cursor=42, done=True))
            store.save(CrawlState(account="me", cursor=7, done=False))
            loaded = store.load()
            self.assertEqual((loaded.account, loaded.cursor, loaded.done), ("me", 7, False))
            db.close()
