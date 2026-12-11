"""Core value objects. Pure data: no I/O, no parsing logic."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime
from email.utils import parseaddr
from enum import Enum
from typing import Optional, Tuple


class AmountSource(str, Enum):
    """Where an amount was read from, ordered by how much we trust it."""

    PAID_LABEL = "paid_label"      # "Total paid", "Amount Paid", "Paid via UPI", "Payable"
    TOTAL_LABEL = "total_label"    # "Grand Total", "Order Total", "Total"
    INVOICE_PDF = "invoice_pdf"    # total row of an attached invoice PDF

    @property
    def confidence(self) -> int:
        return {self.PAID_LABEL: 3, self.TOTAL_LABEL: 2, self.INVOICE_PDF: 1}[self]


@dataclass(frozen=True)
class Amount:
    value: float
    source: AmountSource
    currency: str = "INR"


@dataclass(frozen=True)
class Item:
    """One purchased line: a product, a dish, a ride or a flight."""

    name: str
    quantity: Optional[float] = None
    price: Optional[float] = None


@dataclass(frozen=True)
class MailHeader:
    """The cheap part of an email: enough to decide whether to download it."""

    uid: int
    subject: str
    sender: str
    has_pdf: bool


@dataclass(frozen=True)
class MailMessage:
    """A fully downloaded email with its text already decoded."""

    uid: int
    message_id: str
    subject: str
    sender: str
    sent_at: datetime          # naive, local time
    body_text: str             # plain text of the body (HTML stripped)
    pdf_text: str = ""         # text of every attached PDF, joined

    @property
    def sender_name(self) -> str:
        return parseaddr(self.sender)[0].strip()

    @property
    def sender_address(self) -> str:
        return parseaddr(self.sender)[1].strip().lower()

    @property
    def sender_domain(self) -> str:
        address = self.sender_address
        return address.split("@")[-1] if "@" in address else ""

    @property
    def has_pdf(self) -> bool:
        return bool(self.pdf_text.strip())


@dataclass(frozen=True)
class Transaction:
    """One payment: what was bought, from whom, when, and how much was paid."""

    paid_at: datetime
    merchant: str               # platform, e.g. "Swiggy"
    section: str                # e.g. "Food & Grocery"
    amount: float
    amount_source: AmountSource
    currency: str = "INR"
    vendor: str = ""            # restaurant / seller behind the platform
    items: Tuple[Item, ...] = field(default_factory=tuple)
    order_id: str = ""
    subject: str = ""
    sender: str = ""
    message_id: str = ""
    mail_uid: Optional[int] = None

    @property
    def id(self) -> str:
        """Stable identifier, derived from the email it came from."""
        seed = self.message_id or f"{self.mail_uid}|{self.subject}|{self.paid_at.isoformat()}"
        return hashlib.sha1(seed.encode("utf-8", "ignore")).hexdigest()[:16]

    def with_fallbacks(self, other: "Transaction") -> "Transaction":
        """Fill this record's blanks from another record of the same order.

        Payment happens when the order is placed, so the earliest email wins the time."""
        return replace(
            self,
            paid_at=min(self.paid_at, other.paid_at),
            vendor=self.vendor or other.vendor,
            items=self.items or other.items,
            order_id=self.order_id or other.order_id,
        )
