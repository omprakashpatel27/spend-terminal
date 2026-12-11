"""Transactions -> the JSON the dashboard renders.

Each merchant is treated like a tradable symbol: a spend line and an
order-volume series per day, week, month and year.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional, Sequence

from spend.domain.merchants import OTHER, SECTION_COLORS, MerchantCatalog
from spend.domain.models import Transaction

GRANULARITIES = ("day", "week", "month", "year")
CHANGE_LABELS = {"day": "DoD", "week": "WoW", "month": "MoM", "year": "YoY"}
ALL = "All"
ALL_SYMBOL, ALL_COLOR = "SPND", "#f0b90b"
DATE_FMT = "%Y-%m-%d %H:%M:%S"
RECENT_TRANSACTIONS = 60


def _epoch_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


ALL_TIME_DAYS = 36500   # what the "ALL" range button asks for


def _bucket_start(moment: datetime, granularity: str) -> datetime:
    if granularity == "week":
        return datetime.combine(moment.date() - timedelta(days=moment.weekday()), time.min)
    if granularity == "month":
        return datetime(moment.year, moment.month, 1)
    if granularity == "year":
        return datetime(moment.year, 1, 1)
    return datetime.combine(moment.date(), time.min)


def _pct_change(current: float, previous: Optional[float]) -> Optional[float]:
    if previous is None or previous <= 0:
        return None
    return round((current - previous) / previous * 100, 1)


class DashboardViewBuilder:
    def __init__(self, catalog: MerchantCatalog):
        self._catalog = catalog

    def build(self, transactions: Sequence[Transaction], days: int,
              history_start: Optional[datetime], now: Optional[datetime] = None) -> Dict:
        """`history_start` is the oldest moment the mailbox scan covers (None = everything);
        period-over-period deltas are hidden when the previous period is not covered."""
        now = now or datetime.now()
        cutoff = now - timedelta(days=days)
        prev_cutoff = cutoff - timedelta(days=days)
        current = [t for t in transactions if t.paid_at >= cutoff]
        previous = [t for t in transactions if prev_cutoff <= t.paid_at < cutoff]

        names = self._names(current)
        categories = {ALL: self._category(current, previous)}
        for name in names:
            categories[name] = self._category([t for t in current if t.merchant == name],
                                              [t for t in previous if t.merchant == name])
        grand = categories[ALL]["total"]
        for name, payload in categories.items():
            merchant = self._catalog.get(name)
            payload["symbol"] = ALL_SYMBOL if name == ALL else merchant.symbol
            payload["color"] = ALL_COLOR if name == ALL else merchant.color
            payload["share"] = round(payload["total"] / grand * 100, 1) if grand else 0
        if history_start is not None and history_start > prev_cutoff:
            for payload in categories.values():
                payload["delta"] = None

        sections = self._sections(categories, grand, names)
        # "ALL" reaches back ~100 years; label the range from the first receipt instead.
        shown_from = min(t.paid_at for t in current) if days >= ALL_TIME_DAYS and current else cutoff
        months = sorted({p["month"] for n in names for p in categories[n]["monthly"]})
        return {
            "meta": {
                "generated": now.strftime(DATE_FMT),
                "days": days,
                "since": shown_from.strftime("%Y-%m-%d"),
                "until": now.strftime("%Y-%m-%d"),
                "total": grand,
                "orders": categories[ALL]["orders"],
                "avg": categories[ALL]["avg"],
                "delta": categories[ALL]["delta"],
                "records": len(transactions),
            },
            "order": [ALL] + names,
            "sections": sections,
            "granularities": list(GRANULARITIES),
            "categories": categories,
            "monthly": {
                "months": months,
                "series": {s["name"]: self._monthly_totals(categories, s["categories"], months)
                           for s in sections},
                "colors": {s["name"]: s["color"] for s in sections},
            },
            "distribution": [{"name": s["name"], "total": s["total"], "share": s["share"],
                              "color": s["color"]} for s in sections if s["total"] > 0],
        }

    # ---- pieces
    def _names(self, transactions: List[Transaction]) -> List[str]:
        """Catalog merchants, then every other merchant found in mail, biggest spend first."""
        spend = defaultdict(float)
        for tx in transactions:
            if not self._catalog.is_known(tx.merchant):
                spend[tx.merchant] += tx.amount
        return self._catalog.names + sorted(spend, key=lambda n: (-spend[n], n.lower()))

    def _sections(self, categories: Dict, grand: float, names: List[str]) -> List[Dict]:
        grouped = self._catalog.sections()
        found = [n for n in names if not self._catalog.is_known(n)]
        if found:
            grouped.setdefault(OTHER, []).extend(found)
        result = []
        for name, members in grouped.items():
            total = round(sum(categories[m]["total"] for m in members), 2)
            result.append({
                "name": name,
                "categories": members,
                "total": total,
                "orders": sum(categories[m]["orders"] for m in members),
                "share": round(total / grand * 100, 1) if grand else 0,
                "color": SECTION_COLORS.get(name, "#94a3b8"),
            })
        return result

    @staticmethod
    def _monthly_totals(categories: Dict, members: List[str], months: List[str]) -> List[float]:
        by_month = defaultdict(float)
        for name in members:
            for point in categories[name]["monthly"]:
                by_month[point["month"]] += point["total"]
        return [round(by_month.get(m, 0), 2) for m in months]

    def _category(self, current: List[Transaction], previous: List[Transaction]) -> Dict:
        current = sorted(current, key=lambda t: t.paid_at)
        total = round(sum(t.amount for t in current), 2)
        orders = len(current)
        monthly = defaultdict(lambda: [0.0, 0])
        for tx in current:
            bucket = monthly[tx.paid_at.strftime("%Y-%m")]
            bucket[0] += tx.amount
            bucket[1] += 1
        series = {g: self._series(current, g) for g in GRANULARITIES}
        return {
            "total": total,
            "orders": orders,
            "avg": round(total / orders, 2) if orders else 0,
            "max_order": round(max((t.amount for t in current), default=0), 2),
            "delta": _pct_change(total, sum(t.amount for t in previous)),
            "series": series,
            "sparkline": [p["y"] for p in series["day"]["line"][-30:]],
            "monthly": [{"month": m, "total": round(v[0], 2), "orders": v[1]}
                        for m, v in sorted(monthly.items())],
            "transactions": [self._transaction_json(t) for t in reversed(current[-RECENT_TRANSACTIONS:])],
        }

    @staticmethod
    def _series(transactions: List[Transaction], granularity: str) -> Dict:
        buckets: Dict[datetime, List[float]] = {}
        for tx in transactions:
            bucket = buckets.setdefault(_bucket_start(tx.paid_at, granularity), [0, 0.0])
            bucket[0] += 1
            bucket[1] += tx.amount
        line, volume, prev = [], [], None
        for key in sorted(buckets):
            orders, total = buckets[key][0], round(buckets[key][1], 2)
            change = _pct_change(total, prev)
            x = _epoch_ms(key)
            line.append({"x": x, "y": total, "orders": orders, "change": change})
            volume.append({"x": x, "y": orders, "change": change})
            prev = total
        return {
            "line": line,
            "volume": volume,
            "change": line[-1]["change"] if line else None,
            "change_label": CHANGE_LABELS[granularity],
            "last_total": line[-1]["y"] if line else 0,
            "prev_total": line[-2]["y"] if len(line) > 1 else 0,
        }

    @staticmethod
    def _transaction_json(tx: Transaction) -> Dict:
        return transaction_json(tx)


def transaction_json(tx: Transaction) -> Dict:
    return {
        "date": tx.paid_at.strftime(DATE_FMT),
        "merchant": tx.vendor or tx.merchant,
        "platform": tx.merchant,
        "amount": round(tx.amount, 2),
        "items": [{"name": i.name, "qty": i.quantity, "price": i.price} for i in tx.items],
        "order_id": tx.order_id,
        "subject": tx.subject,
        "source": tx.amount_source.value,
    }
