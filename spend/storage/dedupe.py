"""One order often produces several emails (placed, shipped, delivered, invoice).
This policy decides which records are the same payment and which one to keep."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Tuple

from spend.domain.models import Transaction


class DedupePolicy(ABC):
    @abstractmethod
    def key(self, tx: Transaction) -> Tuple:
        ...

    @abstractmethod
    def merge(self, existing: Transaction, incoming: Transaction) -> Transaction:
        ...


class OrderDedupePolicy(DedupePolicy):
    """Same order id -> same payment. Without an id, the same merchant, amount
    and minute-of-payment is treated as the same payment (a re-sent email)."""

    def key(self, tx: Transaction) -> Tuple:
        if tx.order_id:
            return (tx.merchant, "order", tx.order_id.upper())
        return (tx.merchant, "amount", round(tx.amount, 2), tx.paid_at.strftime("%Y-%m-%d %H:%M"))

    def merge(self, existing: Transaction, incoming: Transaction) -> Transaction:
        winner, loser = ((incoming, existing) if self._rank(incoming) > self._rank(existing)
                         else (existing, incoming))
        return winner.with_fallbacks(loser)

    @staticmethod
    def _rank(tx: Transaction) -> Tuple:
        # Trust the label the amount came from first; then the richer record;
        # then the earlier email (the order confirmation).
        return (tx.amount_source.confidence, len(tx.items), -tx.paid_at.timestamp())
