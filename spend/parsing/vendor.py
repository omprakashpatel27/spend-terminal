"""The restaurant / seller behind a platform order ("Hotel Empire" on Swiggy)."""

from __future__ import annotations

import re
from typing import Sequence, Tuple

from spend.domain.models import MailMessage
from spend.parsing.text import tidy_name

# (field, regex with a `v` group). Fields: subject, body, pdf. Lines are kept in
# body/pdf text, so `[^\n]` stops a match at the end of its line.
VENDOR_RULES: Sequence[Tuple[str, str]] = (
    ("subject", r"\border from (?P<v>[^|]+?)\s*$"),
    ("body", r"thank you for ordering from (?P<v>[^\n]+?)\s*(?:\n|$)"),
    ("pdf", r"Restaurant Name:\s*(?P<v>[^\n]+)"),
    ("pdf", r"Seller Name:\s*(?P<v>[^\n]+?)(?:\s{2,}|\s*GSTIN|\n|$)"),
    ("body", r"\bSeller:\s*(?P<v>[A-Za-z0-9][^\n]*?)(?=\s*-{3,}|\s+Qty|\s+Item|\s+Delivery|\n|$)"),
)


class VendorExtractor:
    def __init__(self, rules: Sequence[Tuple[str, str]] = VENDOR_RULES):
        self._rules = [(field, re.compile(rx, re.I)) for field, rx in rules]

    def extract(self, message: MailMessage) -> str:
        texts = {"subject": message.subject, "body": message.body_text, "pdf": message.pdf_text}
        for field, pattern in self._rules:
            match = pattern.search(texts[field] or "")
            if match:
                vendor = tidy_name(match.group("v"), limit=80)
                if vendor:
                    return vendor
        return ""
