"""Which merchant sent an email."""

from __future__ import annotations

import re
from email.utils import parseaddr
from typing import Optional

from spend.domain.merchants import Merchant, MerchantCatalog


class MerchantClassifier:
    """Order of evidence: subject rule > sender domain > brand name.

    Brand names (in the sender name or subject) are only trusted when the email
    has an invoice PDF, e.g. a Swiggy invoice sent by a restaurant's own address.
    """

    def __init__(self, catalog: MerchantCatalog):
        self._catalog = catalog

    def classify(self, subject: str, sender: str, has_pdf: bool = False) -> Optional[Merchant]:
        subject_low = (subject or "").lower()
        for phrase, name in self._catalog.subject_rules:
            if phrase in subject_low:
                return self._catalog.get(name)
        address = parseaddr(sender or "")[1].lower()
        merchant = self._catalog.by_domain(address.split("@")[-1] if "@" in address else "")
        if merchant is not None:
            return merchant
        return self._by_brand(subject, sender) if has_pdf else None

    def _by_brand(self, subject: str, sender: str) -> Optional[Merchant]:
        haystack = f"{parseaddr(sender or '')[0]} {subject}".lower()
        for merchant in self._catalog:
            if not merchant.match_brand:
                continue
            if any(re.search(rf"\b{re.escape(word)}\b", haystack) for word in merchant.keywords):
                return merchant
        return None
