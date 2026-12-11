import unittest
from datetime import datetime

from spend.analytics.dashboard import ALL_TIME_DAYS, DashboardViewBuilder
from spend.domain.merchants import default_catalog
from spend.domain.models import AmountSource, Transaction

NOW = datetime(2026, 12, 12, 12, 0)


def tx(paid_at: datetime, amount: float = 100.0) -> Transaction:
    return Transaction(paid_at=paid_at, merchant="Flipkart", section="Shopping", amount=amount,
                       amount_source=AmountSource.PAID_LABEL, message_id=f"<{paid_at.isoformat()}>")


class DashboardRangeLabelTest(unittest.TestCase):
    def setUp(self):
        self.builder = DashboardViewBuilder(default_catalog())
        self.transactions = [tx(datetime(2014, 1, 20, 20, 35)), tx(datetime(2026, 12, 1, 9, 0))]

    def test_all_range_starts_at_first_receipt_not_a_century_ago(self):
        meta = self.builder.build(self.transactions, ALL_TIME_DAYS, None, NOW)["meta"]
        self.assertEqual((meta["since"], meta["until"]), ("2014-01-20", "2026-12-12"))

    def test_fixed_ranges_keep_their_calendar_start(self):
        meta = self.builder.build(self.transactions, 30, None, NOW)["meta"]
        self.assertEqual(meta["since"], "2026-11-12")


if __name__ == "__main__":
    unittest.main()
