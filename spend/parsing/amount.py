"""How much was actually paid.

The email body is read first, because it states what left your account
("Paid via Bank ₹239"). A restaurant or seller invoice PDF often shows a
different figure (before platform fees, or one item of a split order), so it
is only used when the body has no usable total.
"""

from __future__ import annotations

import re
from typing import Optional, Sequence, Tuple

from spend.domain.models import Amount, AmountSource, MailMessage
from spend.parsing.text import CURRENCY, MONEY, NUMBER, flatten, to_amount

# (label regex, source). Earlier rules win. Gap = up to 40 non-digit characters
# between the label and the number ("Paid Via Bank ₹239", "Total paid - ₹288").
BODY_RULES: Tuple[Tuple[str, AmountSource], ...] = (
    (r"total\s*(?:amount\s*)?paid", AmountSource.PAID_LABEL),
    (r"amount\s*paid", AmountSource.PAID_LABEL),
    (r"paid\s*(?:via|using|with|by)\b", AmountSource.PAID_LABEL),
    (r"(?:total\s*)?amount\s*payable(?:\s*on\s*delivery)?", AmountSource.PAID_LABEL),
    (r"(?:net|total)\s*payable", AmountSource.PAID_LABEL),
    (r"you\s*paid", AmountSource.PAID_LABEL),
    (r"grand\s*total", AmountSource.TOTAL_LABEL),
    (r"order\s*total", AmountSource.TOTAL_LABEL),
    (r"total\s*(?:amount|fare|price|charges?|cost)", AmountSource.TOTAL_LABEL),
    (r"final\s*total|bill\s*total|final\s*amount|net\s*amount", AmountSource.TOTAL_LABEL),
    # bare "Total", but not "Sub Total", "Item(s) total", "Total taxes/savings"
    (r"(?<![a-z(])(?<!sub\s)(?<!sub)(?<!\)\s)total(?!\s*(?:tax|saving|discount|item|qty|quantity))",
     AmountSource.TOTAL_LABEL),
)

INVOICE_LABELS: Tuple[str, ...] = (
    r"grand\s*total", r"invoice\s*total", r"total\s*invoice\s*value",
    r"amount\s*payable", r"net\s*(?:amount|payable)", r"total\s*(?:amount|payable)",
    r"total\s*price(?!\s*in\s*words)",
)

GAP = r"[^0-9₹₨]{0,40}?"


class AmountExtractor:
    def __init__(self, body_rules: Sequence[Tuple[str, AmountSource]] = BODY_RULES,
                 invoice_labels: Sequence[str] = INVOICE_LABELS):
        self._body_rules = [(re.compile(label + GAP + MONEY, re.I), source)
                            for label, source in body_rules]
        self._invoice_labels = [re.compile(label, re.I) for label in invoice_labels]

    def extract(self, message: MailMessage) -> Optional[Amount]:
        return self.from_body(message.body_text) or self.from_invoice(message.pdf_text)

    def from_body(self, text: str) -> Optional[Amount]:
        flat = flatten(text)
        for pattern, source in self._body_rules:
            for match in pattern.finditer(flat):
                value = to_amount(match.group(1))
                if value is not None:
                    return Amount(value, source)
        return None

    def from_invoice(self, text: str) -> Optional[Amount]:
        """Invoice tables put several numbers on the total row
        ("Grand Total 2475.24 123.76 0.0 2599.00"): the last one is the total."""
        flat = flatten(text)
        for label in self._invoice_labels:
            for match in label.finditer(flat):
                segment = flat[match.end():match.end() + 160]
                segment = re.split(r"(?:amount|price)\s*in\s*words", segment, flags=re.I)[0]
                values = self._number_run(segment)
                if values:
                    return Amount(values[-1], AmountSource.INVOICE_PDF)
        return None

    @staticmethod
    def _number_run(segment: str):
        """Numbers right after the label, stopping at the next word."""
        first = re.search(r"(?<![A-Za-z0-9])[0-9]", segment)
        if not first or first.start() > 40:
            return []
        run = segment[first.start():]
        word = re.search(rf"(?<![A-Za-z])(?!{CURRENCY}\b)[A-Za-z]{{2,}}", run, re.I)
        if word:
            run = run[:word.start()]
        values = [to_amount(m.group(1)) for m in re.finditer(r"(?<![A-Za-z0-9.])" + NUMBER, run)]
        return [v for v in values if v is not None]
