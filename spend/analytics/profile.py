"""Transactions -> the "you as a spender" analysis on the profile page.

Complements DashboardViewBuilder (per-merchant charts): headline numbers, when
you spend (year / weekday / hour), who gets your money, your biggest purchases
and what you buy most.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from spend.analytics.dashboard import ALL_TIME_DAYS, transaction_json
from spend.domain.merchants import MerchantCatalog
from spend.domain.models import Transaction

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
TOP_MERCHANTS = 10
BIGGEST = 8
TOP_ITEMS = 8
# Item names that say nothing about what was bought.
GENERIC_ITEMS = re.compile(
    r"^(?:items?|orders?|total|sub ?total|discount|tip|tax|gst)$"
    r"|\b(?:fees?|charges?)$"              # delivery fee, platform fee, handling charges
    r"|\bride\b|^flight\b", re.I)          # trips are not "things you bought"


class ProfileAnalyticsBuilder:
    def __init__(self, catalog: MerchantCatalog):
        self._catalog = catalog

    def build(self, transactions: List[Transaction], days: int,
              now: Optional[datetime] = None) -> Dict:
        now = now or datetime.now()
        cutoff = now - timedelta(days=days)
        txs = sorted((t for t in transactions if t.paid_at >= cutoff), key=lambda t: t.paid_at)
        first = txs[0].paid_at if txs else None
        start = first if (days >= ALL_TIME_DAYS and first) else cutoff
        return {
            "range": {"days": days, "since": start.strftime("%Y-%m-%d"),
                      "until": now.strftime("%Y-%m-%d")},
            "kpis": self._kpis(txs, start, now),
            "by_year": self._by_year(txs),
            "by_weekday": self._by_weekday(txs),
            "by_hour": self._by_hour(txs),
            "top_merchants": self._top_merchants(txs),
            "biggest": [transaction_json(t) for t in
                        sorted(txs, key=lambda t: t.amount, reverse=True)[:BIGGEST]],
            "top_items": self._top_items(txs),
        }

    # ---- pieces
    @staticmethod
    def _kpis(txs: List[Transaction], start: datetime, now: datetime) -> Dict:
        total = round(sum(t.amount for t in txs), 2)
        months = max(1, (now.year - start.year) * 12 + now.month - start.month + 1)
        per_day = defaultdict(float)
        for t in txs:
            per_day[t.paid_at.date()] += t.amount
        top_day = max(per_day.items(), key=lambda kv: kv[1]) if per_day else None
        return {
            "total": total,
            "orders": len(txs),
            "avg_order": round(total / len(txs), 2) if txs else 0,
            "per_month": round(total / months, 2),
            "merchants": len({t.merchant for t in txs}),
            "biggest": round(max((t.amount for t in txs), default=0), 2),
            "active_days": len(per_day),
            "first_receipt": txs[0].paid_at.strftime("%Y-%m-%d") if txs else None,
            "top_day": ({"date": top_day[0].isoformat(), "total": round(top_day[1], 2)}
                        if top_day else None),
        }

    @staticmethod
    def _by_year(txs: List[Transaction]) -> List[Dict]:
        years: Dict[int, List[float]] = defaultdict(lambda: [0.0, 0])
        for t in txs:
            years[t.paid_at.year][0] += t.amount
            years[t.paid_at.year][1] += 1
        return [{"year": y, "total": round(v[0], 2), "orders": v[1]} for y, v in sorted(years.items())]

    @staticmethod
    def _by_weekday(txs: List[Transaction]) -> List[Dict]:
        totals, orders = [0.0] * 7, [0] * 7
        for t in txs:
            totals[t.paid_at.weekday()] += t.amount
            orders[t.paid_at.weekday()] += 1
        return [{"day": WEEKDAYS[i], "total": round(totals[i], 2), "orders": orders[i]} for i in range(7)]

    @staticmethod
    def _by_hour(txs: List[Transaction]) -> List[Dict]:
        totals, orders = [0.0] * 24, [0] * 24
        for t in txs:
            totals[t.paid_at.hour] += t.amount
            orders[t.paid_at.hour] += 1
        return [{"hour": h, "total": round(totals[h], 2), "orders": orders[h]} for h in range(24)]

    def _top_merchants(self, txs: List[Transaction]) -> List[Dict]:
        totals: Dict[str, List[float]] = defaultdict(lambda: [0.0, 0])
        for t in txs:
            totals[t.merchant][0] += t.amount
            totals[t.merchant][1] += 1
        grand = sum(v[0] for v in totals.values()) or 1
        ranked = sorted(totals.items(), key=lambda kv: -kv[1][0])[:TOP_MERCHANTS]
        result = []
        for name, (total, count) in ranked:
            merchant = self._catalog.get(name)
            result.append({"name": name, "symbol": merchant.symbol, "color": merchant.color,
                           "section": merchant.section, "total": round(total, 2), "orders": count,
                           "share": round(total / grand * 100, 1)})
        return result

    @staticmethod
    def _top_items(txs: List[Transaction]) -> List[Dict]:
        """Most-bought items by quantity, and on how many orders they appeared."""
        quantity: Counter = Counter()
        orders: Counter = Counter()
        label: Dict[str, str] = {}
        for t in txs:
            seen = set()
            for item in t.items:
                name = re.sub(r"\s+", " ", item.name).strip()
                key = name.lower()
                if len(key) < 3 or GENERIC_ITEMS.search(key):
                    continue
                quantity[key] += item.quantity if item.quantity and item.quantity > 0 else 1
                if key not in seen:
                    orders[key] += 1
                    seen.add(key)
                label.setdefault(key, name)
        ranked = sorted(quantity, key=lambda k: (-orders[k], -quantity[k], k))[:TOP_ITEMS]
        return [{"name": label[k][:80], "quantity": round(quantity[k], 2), "orders": orders[k]}
                for k in ranked]
