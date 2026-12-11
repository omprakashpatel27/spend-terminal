"""Email -> Transaction. Composes the single-purpose extractors."""

from __future__ import annotations

from typing import Optional

from spend.domain.merchants import OTHER
from spend.domain.models import AmountSource, MailMessage, Transaction
from spend.parsing.amount import AmountExtractor
from spend.parsing.classifier import MerchantClassifier
from spend.parsing.filters import ReceiptSubjectPolicy, UnknownMerchantPolicy
from spend.parsing.merchant_name import UnknownMerchantNamer
from spend.parsing.order_id import OrderIdExtractor
from spend.parsing.profiles import ProfileRegistry
from spend.parsing.vendor import VendorExtractor


class ReceiptParser:
    def __init__(self, classifier: MerchantClassifier, subject_policy: ReceiptSubjectPolicy,
                 amounts: AmountExtractor, order_ids: OrderIdExtractor,
                 vendors: VendorExtractor, profiles: ProfileRegistry,
                 unknown_policy: UnknownMerchantPolicy, include_unknown_merchants: bool,
                 namer: Optional[UnknownMerchantNamer] = None):
        self._classifier = classifier
        self._subjects = subject_policy
        self._amounts = amounts
        self._order_ids = order_ids
        self._vendors = vendors
        self._profiles = profiles
        self._unknown = unknown_policy
        self._include_unknown = include_unknown_merchants
        self._namer = namer or UnknownMerchantNamer()

    def parse(self, message: MailMessage) -> Optional[Transaction]:
        """A Transaction when the email is a receipt with a readable amount, else None."""
        if not self._subjects.accepts(message.subject, message.has_pdf):
            return None

        merchant = self._classifier.classify(message.subject, message.sender, message.has_pdf)
        unknown = merchant is None
        if unknown:
            if not self._include_unknown or self._unknown.is_noise(message):
                return None
            name = self._namer.name(message.sender_name, message.sender_domain, message.subject)
            section = OTHER
        else:
            name, section = merchant.name, merchant.section

        profile = self._profiles.for_merchant(name)
        if not profile.acceptance.accepts(message):
            return None

        amount = self._amounts.extract(message)
        if amount is None:
            return None
        if unknown and amount.source is AmountSource.INVOICE_PDF:
            return None   # a PDF alone (payslip, policy, statement) is too weak for unknown senders

        vendor = self._vendors.extract(message)
        if unknown and vendor and name.lower() in vendor.lower():
            vendor = ""   # "Anthropic, PBC" adds nothing next to the merchant "Anthropic"

        return Transaction(
            paid_at=message.sent_at,
            merchant=name,
            section=section,
            amount=round(amount.value, 2),
            amount_source=amount.source,
            currency=amount.currency,
            vendor=vendor,
            items=tuple(profile.items.extract(message)),
            order_id=self._order_ids.extract(message),
            subject=message.subject,
            sender=message.sender_address,
            message_id=message.message_id,
            mail_uid=message.uid,
        )
