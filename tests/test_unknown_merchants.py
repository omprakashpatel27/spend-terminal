import os
import tempfile
import unittest
from datetime import datetime

from spend.analytics.dashboard import ALL_TIME_DAYS, DashboardViewBuilder
from spend.domain.merchants import LEGACY_OTHERS_NAME, OTHER, default_catalog
from spend.domain.models import AmountSource, Transaction
from spend.parsing.merchant_name import UnknownMerchantNamer
from spend.storage.dedupe import OrderDedupePolicy
from spend.storage.migrations import relabel_legacy_others
from spend.storage.repository import CsvTransactionRepository


class NamerTest(unittest.TestCase):
    def setUp(self):
        self.namer = UnknownMerchantNamer()

    def test_names(self):
        cases = [
            (("Anthropic, PBC", "mail.anthropic.com", "Your receipt from Anthropic, PBC"), "Anthropic"),
            (("", "intrcity.com", "IntrCity SmartBus Ticket-PNR - IC1"), "IntrCity"),
            (("", "irctc.co.in", "Booking Confirmation on IRCTC, Train: 12252"), "IRCTC"),
            (("", "iitb.ac.in", "Receipt of registration"), "IITB"),
            (("Cashfree Care", "cashfreemail.com", "Payment successful"), "Cashfree"),
            (("Google Play", "google.com", "Your Google Play Order Receipt"), "Google Play"),
            (("no-reply", "email.udemy.com", "Order confirmation"), "Udemy"),
            (("Support Team", "thrillophilia.com", "Payment Successful"), "Thrillophilia"),
        ]
        for args, expected in cases:
            self.assertEqual(self.namer.name(*args), expected, args)


class CatalogTest(unittest.TestCase):
    def test_found_merchants_get_their_own_ticker_and_colour(self):
        catalog = default_catalog()
        anthropic = catalog.get("Anthropic")
        self.assertEqual((anthropic.symbol, anthropic.section), ("ANTH", OTHER))
        self.assertIs(catalog.get("Anthropic"), anthropic)                # stable
        self.assertNotEqual(catalog.get("Anthropix").symbol, "ANTH")      # no clashes
        self.assertEqual(catalog.get("Swiggy").symbol, "SWGY")            # catalog wins
        self.assertFalse(catalog.is_known("Anthropic"))
        self.assertEqual((catalog.get("Google Play").symbol, catalog.get("Google Forms").symbol),
                         ("GPLA", "GFOR"))


def tx(merchant, amount, day, vendor="", sender="", subject=""):
    return Transaction(paid_at=datetime(2026, 11, day, 10), merchant=merchant, section=OTHER,
                       amount=amount, amount_source=AmountSource.PAID_LABEL, vendor=vendor,
                       sender=sender, subject=subject, message_id=f"<{merchant}{day}>")


class MigrationAndDashboardTest(unittest.TestCase):
    def test_saved_others_rows_get_real_names(self):
        with tempfile.TemporaryDirectory() as d:
            repo = CsvTransactionRepository(os.path.join(d, "t.csv"), OrderDedupePolicy())
            repo.upsert_many([
                tx(LEGACY_OTHERS_NAME, 23999.01, 1, "Anthropic, PBC", "invoice@mail.anthropic.com", "Your receipt"),
                tx(LEGACY_OTHERS_NAME, 2141, 2, "intrcity.com", "noreply@intrcity.com", "IntrCity SmartBus Ticket"),
            ])
            self.assertEqual(relabel_legacy_others(repo), 2)
            self.assertEqual(relabel_legacy_others(repo), 0)               # runs once
            rows = CsvTransactionRepository(os.path.join(d, "t.csv"), OrderDedupePolicy()).all()
            self.assertEqual([(t.merchant, t.vendor) for t in rows], [("Anthropic", ""), ("IntrCity", "")])

    def test_each_found_merchant_is_its_own_watchlist_entry(self):
        view = DashboardViewBuilder(default_catalog()).build(
            [tx("IntrCity", 2141, 2), tx("Anthropic", 23999, 1), tx("IntrCity", 2192, 3)],
            ALL_TIME_DAYS, None, datetime(2026, 12, 12))
        self.assertNotIn(LEGACY_OTHERS_NAME, view["order"])
        self.assertEqual(view["order"][-2:], ["Anthropic", "IntrCity"])   # biggest spend first
        other = next(s for s in view["sections"] if s["name"] == OTHER)
        self.assertEqual(other["categories"], ["Anthropic", "IntrCity"])
        self.assertEqual(view["categories"]["IntrCity"]["orders"], 2)
        self.assertEqual(view["categories"]["Anthropic"]["symbol"], "ANTH")


if __name__ == "__main__":
    unittest.main()
