"""Cheap decisions made before and after downloading an email."""

from __future__ import annotations

from typing import Iterable

from spend.domain.models import MailHeader, MailMessage
from spend.parsing.classifier import MerchantClassifier

RECEIPT_WORDS = (
    "order", "invoice", "receipt", "payment", "paid", "delivered", "shipped",
    "billed", "bill", "purchase", "booking", "trip", "premium", "renewal",
    "subscription", "confirmation", "transaction", "charges", "dues",
    "maintenance", "ticket", "itinerary", "successfully placed",
)
MARKETING_WORDS = (
    "% off", "off on", "sale", "deal", "offer", "coupon", "cashback", "reward",
    "congrats", "win ", "winner", "giveaway", "free", "trial", "upgrade",
    "discount", "starting at", "book now", "shop now", "buy now", "apply now",
    "hiring", "job alert", "invitation", "newsletter", "digest", "webinar",
    "subscribe", "last chance", "limited time", "lowest price", "best price",
    "recommend", "pre-approved", "pay later",
)
SKIP_WORDS = (
    "refund", "cancelled", "canceled", "cancellation", "return picked", "failed",
    "payment due", "statement", "verification code", "one time password",
)


class ReceiptSubjectPolicy:
    """Does a subject line look like a receipt (rather than an ad or a refund)?"""

    def __init__(self, receipt_words: Iterable[str] = RECEIPT_WORDS,
                 marketing_words: Iterable[str] = MARKETING_WORDS,
                 skip_words: Iterable[str] = SKIP_WORDS):
        self._receipt = tuple(receipt_words)
        self._marketing = tuple(marketing_words)
        self._skip = tuple(skip_words)

    def accepts(self, subject: str, has_pdf: bool) -> bool:
        text = (subject or "").lower()
        if any(word in text for word in self._skip):
            return False
        if has_pdf:
            return True     # an attached invoice outweighs a salesy subject
        if any(word in text for word in self._marketing):
            return False
        return any(word in text for word in self._receipt)


NOISE_SENDERS = (
    "groww", "vested", "indstocks", "zerodha", "upstox", "angelone", "mfcentral",
    "kfintech", "cams", "nsdl", "cdsl", "smallcase", "linkedin", "medium",
    "substack", "indmoney", "splitwise", "indeed", "naukri", "cutshort", "quora",
)
BANK_DOMAINS = (
    "hdfcbank", "icicibank", "axisbank", "onlinesbi", "sbi", "kotak", "yesbank",
    "indusind", "idfcbank", "rbl", "federalbank", "amex", "americanexpress",
    "hsbc", "citibank", "dbsbank", "paytm", "phonepe", "razorpay", "cred",
)
NOISE_BODY = (
    "portfolio value", "holdings", "net worth", "mutual fund", "demat",
    "sip installment", "market wrap", "investment value", "credit card statement",
    "minimum amount due",
)


# Senders outside the catalog must say plainly that the email is a receipt.
STRONG_RECEIPT_WORDS = (
    "receipt", "invoice", "ticket", "booking confirm", "booking id", "order confirm",
    "order placed", "successfully placed", "payment successful", "payment received",
    "payment confirm", "thank you for your payment", "thanks for your payment",
    "you paid", "amount paid", "paid successfully", "bill for", "your bill",
    "subscription confirm", "renewal confirm", "purchase confirm",
)
SHIPPING_STATUS_WORDS = ("out for delivery", "shipped", "dispatched", "delivered", "in transit")


class UnknownMerchantPolicy:
    """Unknown senders are the noisiest source: ads quoting prices, banks
    re-announcing payments, couriers re-announcing orders, brokers sending
    portfolio values. Only clear receipts get through."""

    def subject_allows(self, subject: str) -> bool:
        text = (subject or "").lower()
        if any(word in text for word in SHIPPING_STATUS_WORDS):
            return False   # a courier update repeats an order already counted
        return any(word in text for word in STRONG_RECEIPT_WORDS)

    def is_noise(self, message: MailMessage) -> bool:
        if not self.subject_allows(message.subject):
            return True
        domain = message.sender_domain
        if any(bank in domain for bank in BANK_DOMAINS):
            return True
        header = f"{message.sender_name} {message.subject} {message.sender_address}".lower()
        if any(word in header for word in NOISE_SENDERS):
            return True
        head = message.body_text[:2000].lower()
        return any(word in head for word in NOISE_BODY)


class CandidateSelector:
    """Header-only check: is this email worth downloading in full?"""

    def __init__(self, classifier: MerchantClassifier, subject_policy: ReceiptSubjectPolicy,
                 unknown_policy: UnknownMerchantPolicy, include_unknown_merchants: bool):
        self._classifier = classifier
        self._subjects = subject_policy
        self._unknown = unknown_policy
        self._include_unknown = include_unknown_merchants

    def is_candidate(self, header: MailHeader) -> bool:
        if not self._subjects.accepts(header.subject, header.has_pdf):
            return False
        if self._classifier.classify(header.subject, header.sender, header.has_pdf) is not None:
            return True
        return self._include_unknown and self._unknown.subject_allows(header.subject)
