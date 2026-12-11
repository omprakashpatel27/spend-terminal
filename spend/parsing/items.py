"""What was bought.

Every extractor implements ItemExtractor. Most merchants list their items as
repeated rows, so one configurable RegexRowExtractor covers them; rides and
flights have their own small extractors. A merchant whose layout is unknown
falls back to the product named in the subject line.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import List, Optional, Sequence

from spend.domain.models import Item, MailMessage
from spend.parsing.text import between, flatten, tidy_name, to_number

MAX_ITEMS = 25


class ItemExtractor(ABC):
    @abstractmethod
    def extract(self, message: MailMessage) -> List[Item]:
        ...


class RegexRowExtractor(ItemExtractor):
    """Repeated item rows inside a section of the email.

    `row` must define a `name` group and may define `qty` and `price`.
    `start` / `end` bound the section (regexes); `use_pdf` reads the invoice instead.
    """

    def __init__(self, row: str, start: Optional[str] = None, end: Optional[str] = None,
                 use_pdf: bool = False):
        self._row = re.compile(row, re.I)
        self._start = start
        self._end = end
        self._use_pdf = use_pdf

    def extract(self, message: MailMessage) -> List[Item]:
        text = flatten(message.pdf_text if self._use_pdf else message.body_text)
        if self._start or self._end:
            text = between(text, self._start, self._end)
        items = []
        for match in self._row.finditer(text):
            groups = match.groupdict()
            name = tidy_name(groups.get("name") or "")
            if not name or not re.search(r"[A-Za-z]", name):
                continue
            items.append(Item(name, to_number(groups.get("qty")), to_number(groups.get("price"))))
            if len(items) >= MAX_ITEMS:
                break
        return items


class UberTripExtractor(ItemExtractor):
    TRIP = re.compile(
        r"Trip details\s+(?P<kind>[A-Za-z][\w ]{0,20}?)\s+(?P<km>[\d.]+)\s*kilomet(?:er|re)s?,?"
        r"\s*(?P<min>\d+)\s*min", re.I)

    def extract(self, message: MailMessage) -> List[Item]:
        match = self.TRIP.search(flatten(message.body_text))
        if not match:
            return [Item("Uber ride")]
        return [Item(f"{match['kind'].strip()} ride · {match['km']} km, {match['min']} min")]


class FlightExtractor(ItemExtractor):
    """IndiGo itinerary row: '01 Jan 26 Delhi 22:10 6E 123 ( A321) 21:10 Mumbai (T 1)'."""

    LEG = re.compile(
        r"(?P<date>\d{1,2} [A-Za-z]{3} \d{2,4}) (?P<src>[A-Za-z][A-Za-z .]+?)(?: \(T ?\d\))? "
        r"\d{1,2}:\d{2} (?P<flight>6E ?\d{2,4})\s*\([^)]*\)\s*\d{1,2}:\d{2} "
        r"(?P<dst>[A-Za-z][A-Za-z .]+?)(?= \(T|\s+\d{1,2}:\d{2})")

    def extract(self, message: MailMessage) -> List[Item]:
        legs = [Item(f"Flight {m['flight']} {m['src'].strip()} → {m['dst'].strip()} ({m['date']})")
                for m in self.LEG.finditer(flatten(message.body_text))]
        return legs[:MAX_ITEMS]


class SubjectItemExtractor(ItemExtractor):
    """'Shipped: “Steel Bottle...”', 'Your order for Example Book... has been placed'."""

    PATTERNS = (
        r"[“\"](?P<name>[^”\"]{3,})[”\"]",
        r"your order for (?P<name>.+?) (?:has been|is|was)\b",
        r"order of (?P<name>.+?) (?:has been|is|was)\b",
    )

    def extract(self, message: MailMessage) -> List[Item]:
        for pattern in self.PATTERNS:
            match = re.search(pattern, message.subject or "", re.I)
            if match:
                name = tidy_name(match.group("name"))
                if name:
                    return [Item(name)]
        return []


class FirstNonEmpty(ItemExtractor):
    """Tries extractors in order; the first that finds anything wins."""

    def __init__(self, extractors: Sequence[ItemExtractor]):
        self._extractors = list(extractors)

    def extract(self, message: MailMessage) -> List[Item]:
        for extractor in self._extractors:
            items = extractor.extract(message)
            if items:
                return items
        return []
