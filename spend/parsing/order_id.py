"""Order / booking reference numbers, used to merge several emails of one order."""

from __future__ import annotations

import re
from typing import Sequence

from spend.domain.models import MailMessage

HAS_DIGIT = r"(?=[A-Z\-]*\d)"

ORDER_ID_PATTERNS: Sequence[str] = (
    r"\b(OD\d{10,})\b",                                             # Flipkart
    r"\b(\d{3}-\d{7}-\d{7})\b",                                     # Amazon
    rf"order\s*(?:id|no\.?|number|#)\s*[:\-]?\s*{HAS_DIGIT}([A-Z0-9][A-Z0-9\-]{{5,}})",
    rf"booking\s*(?:id|ref(?:erence)?)\s*[:\-]?\s*{HAS_DIGIT}([A-Z0-9][A-Z0-9\-]{{5,}})",
    r"PNR(?:\s*/\s*Booking\s*Ref\.?)?\s*[:\-]\s*([A-Z0-9]{6})\b",   # airlines
    r"\bitinerary\s*[-:]\s*([A-Z0-9]{5,})\b",
)


class OrderIdExtractor:
    def __init__(self, patterns: Sequence[str] = ORDER_ID_PATTERNS):
        self._patterns = [re.compile(p, re.I) for p in patterns]

    def extract(self, message: MailMessage) -> str:
        for text in (message.subject, message.body_text, message.pdf_text):
            for pattern in self._patterns:
                match = pattern.search(text or "")
                if match:
                    return match.group(1).strip().upper()
        return ""
