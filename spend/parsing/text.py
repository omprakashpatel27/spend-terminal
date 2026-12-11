"""Small text helpers shared by the extractors."""

from __future__ import annotations

import re
from typing import Optional

# ₹ 1,234.50 | Rs. 99 | Rs 99 | INR 99 | ₨. 245.0  (the currency prefix is optional)
CURRENCY = r"(?:₹|rs\.?|inr|₨\.?)"
NUMBER = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?![0-9])"
MONEY = rf"(?:{CURRENCY}\s*)?{NUMBER}"

MIN_AMOUNT = 1.0
MAX_AMOUNT = 1_000_000.0


def flatten(text: str) -> str:
    """Collapse all whitespace so patterns can span the line breaks of HTML mail."""
    return re.sub(r"\s+", " ", text or "").strip()


def to_amount(raw: str) -> Optional[float]:
    try:
        value = float(raw.replace(",", ""))
    except (AttributeError, ValueError):
        return None
    return value if MIN_AMOUNT <= value <= MAX_AMOUNT else None


def to_number(raw: Optional[str]) -> Optional[float]:
    try:
        return float(raw.replace(",", "")) if raw else None
    except ValueError:
        return None


def between(text: str, start: Optional[str], end: Optional[str]) -> str:
    """The part of `text` after the first `start` match and before the next `end`
    match (regexes, case-insensitive). Returns "" when `start` is absent."""
    if start:
        match = re.search(start, text, re.I)
        if not match:
            return ""
        text = text[match.end():]
    if end:
        match = re.search(end, text, re.I)
        if match:
            text = text[:match.start()]
    return text


def tidy_name(name: str, limit: int = 120) -> str:
    name = re.sub(r"\s+", " ", name or "").strip(" -–:*•|,.\"'“”")
    return name.replace("|", "/")[:limit]
