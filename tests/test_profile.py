import unittest
from datetime import datetime

from spend.analytics.profile import ProfileAnalyticsBuilder
from spend.domain.merchants import default_catalog
from spend.domain.models import Item
from tests.test_storage import tx

NOW = datetime(2026, 12, 12, 12, 0)


class ProfileAnalyticsTest(unittest.TestCase):
    def build(self, txs, days=36500):
        return ProfileAnalyticsBuilder(default_catalog()).build(txs, days, now=NOW)

    def setUp(self):
        self.txs = [
            tx(order_id="A", paid_at=datetime(2026, 12, 7, 21), amount=300.0, merchant="Swiggy", section="Food",
               items=(Item("Masala Dosa", 2, 150), Item("Delivery fee"))),
            tx(order_id="B", paid_at=datetime(2026, 12, 5, 21), amount=100.0, merchant="Swiggy", section="Food",
               items=(Item("Masala Dosa", 1, 100),)),
            tx(order_id="C", paid_at=datetime(2025, 1, 4, 9), amount=1000.0, merchant="Flipkart",
               items=(Item("Headphones", 1, 1000),)),
            tx(order_id="D", paid_at=datetime(2026, 12, 1, 8), amount=250.0, merchant="Uber", section="Travel",
               items=(Item("Uber ride"),)),
        ]

    def test_headline_numbers(self):
        k = self.build(self.txs)["kpis"]
        self.assertEqual((k["total"], k["orders"], k["merchants"], k["biggest"]), (1650.0, 4, 3, 1000.0))
        self.assertEqual(k["first_receipt"], "2025-01-04")
        self.assertEqual(k["top_day"], {"date": "2025-01-04", "total": 1000.0})

    def test_when_you_spend(self):
        p = self.build(self.txs)
        self.assertEqual([y["year"] for y in p["by_year"]], [2025, 2026])
        self.assertEqual(p["by_hour"][21]["orders"], 2)
        self.assertEqual(p["by_weekday"][5]["orders"], 2)   # two Saturdays
        self.assertEqual(p["by_weekday"][5]["day"], "Sat")

    def test_rankings(self):
        p = self.build(self.txs)
        self.assertEqual(p["top_merchants"][0]["name"], "Flipkart")
        self.assertEqual(p["biggest"][0]["amount"], 1000.0)
        names = [i["name"] for i in p["top_items"]]
        self.assertEqual(names[0], "Masala Dosa")           # on 2 orders
        self.assertNotIn("Delivery fee", names)
        self.assertNotIn("Uber ride", names)                # trips aren't things you bought

    def test_range_filters(self):
        p = self.build(self.txs, days=30)
        self.assertEqual(p["kpis"]["orders"], 3)
        self.assertEqual(p["range"]["since"], "2026-11-12")


if __name__ == "__main__":
    unittest.main()
