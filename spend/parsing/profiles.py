"""Per-merchant parsing behaviour (strategy objects), looked up by merchant name.

To support a new email layout, register a profile here; the parser itself
does not change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Optional

from spend.domain.models import MailMessage
from spend.parsing.items import (
    FirstNonEmpty, FlightExtractor, ItemExtractor, RegexRowExtractor,
    SubjectItemExtractor, UberTripExtractor,
)

RUPEE = r"(?:₹|Rs\.?|₨\.?)\s*"
PRICE = r"(?P<price>[\d,]+(?:\.\d{1,2})?)"


# ---------------------------------------------------------------- acceptance rules

class AcceptancePolicy(ABC):
    """Some merchants send receipt-looking mail that is not a payment."""

    @abstractmethod
    def accepts(self, message: MailMessage) -> bool:
        ...


class AcceptAll(AcceptancePolicy):
    def accepts(self, message: MailMessage) -> bool:
        return True


@dataclass(frozen=True)
class SubjectContains(AcceptancePolicy):
    phrase: str

    def accepts(self, message: MailMessage) -> bool:
        return self.phrase in (message.subject or "").lower()


# ---------------------------------------------------------------- profiles

@dataclass(frozen=True)
class ParsingProfile:
    items: ItemExtractor = field(default_factory=SubjectItemExtractor)
    acceptance: AcceptancePolicy = field(default_factory=AcceptAll)


def _with_subject_fallback(*extractors: ItemExtractor) -> ItemExtractor:
    return FirstNonEmpty([*extractors, SubjectItemExtractor()])


def default_profiles() -> Dict[str, ParsingProfile]:
    swiggy_items = RegexRowExtractor(
        row=rf"(?P<name>[^₹]+?)\s+x\s?(?P<qty>\d+)\s+{RUPEE}{PRICE}",
        start=r"BILL DETAILS|Item Bill|Your Order",
        end=r"Item Total|Restaurant Packaging|Packaging|Platform fee|Delivery Fee|Taxes|Paid Via")
    return {
        "Swiggy": ParsingProfile(_with_subject_fallback(swiggy_items)),
        "Swiggy Dineout": ParsingProfile(_with_subject_fallback()),
        "Instamart": ParsingProfile(_with_subject_fallback(RegexRowExtractor(
            row=rf"(?P<qty>\d+)\s*x\s+(?P<name>[^₹]+?)\s+{RUPEE}{PRICE}",
            start=r"Order Items", end=r"Order Summary|Item Bill"))),
        "Zomato": ParsingProfile(_with_subject_fallback(RegexRowExtractor(
            row=r"(?P<qty>\d+)\s*X\s+(?P<name>.+?)(?=\s+\d+\s*X\s|\s*$)",
            start=r"ORDER ID:\s*\d+\s*(?:Delivered)?", end=r"Total paid|Item Total|Taxes"))),
        "Dominos": ParsingProfile(_with_subject_fallback(RegexRowExtractor(
            row=r"(?P<name>\S.*?)\s+(?P<qty>\d{1,2})\s+(?P<price>\d+\.\d{2})(?=\s|$)",
            start=r"Items\s+Qty\s+Price", end=r"Sub Total"))),
        "BigBasket": ParsingProfile(_with_subject_fallback(RegexRowExtractor(
            # the row number must not be the tail of the previous row's "Rs. 12.4" savings
            row=(r"(?<![\d.,])(?<!Rs\.\s)(?<!Rs\.)\b\d{1,3}\s+(?P<name>[A-Za-z][^\n]*?)\s+"
                 r"(?P<qty>\d+(?:\.\d+)?)\s+"
                 rf"Rs\.\s*[\d,.]+\s+Rs\.\s*{PRICE}"),
            start=r"Savings", end=r"Delivery Charges|Sub\s*Total\s*:|Total\s*Amount|Final Total"))),
        "Amazon": ParsingProfile(_with_subject_fallback(RegexRowExtractor(
            row=rf"\*\s*(?P<name>.+?)\s+Quantity:\s*(?P<qty>\d+)\s+{PRICE}\s*INR"))),
        "Flipkart": ParsingProfile(_with_subject_fallback(
            # 2014 layout: "1. <item name> (... Ordered Quantity: 1, Price/ Unit: Rs. 100, ..."
            RegexRowExtractor(
                row=(r"\d+\.\s+(?P<name>[^()]+?)\s*\(Estimated Shipment.*?Ordered Quantity:\s*"
                     rf"(?P<qty>\d+),\s*Price/\s*Unit:\s*{RUPEE}{PRICE}")),
            # 2019 layout: "... click here <item name> ₨. 100.0 Delivery by Fri,
            # Jun 07 Seller: X Qty: 1 Item(s) total ...". Each row ends at "Delivery by/Details".
            RegexRowExtractor(
                row=(rf"(?P<name>[A-Z][^₨₹]{{2,100}}?)\s+{RUPEE}{PRICE}"
                     r"(?=\s+Delivery\s+(?:by|Details)[^₨]*?(?:₨[^Q]*?)?Qty:\s*(?P<qty>\d+))"),
                start=r"click here", end=r"Item\(s\) total"),
        )),
        "Myntra": ParsingProfile(_with_subject_fallback(),
                                 acceptance=SubjectContains("confirmation")),
        "Uber": ParsingProfile(UberTripExtractor(), acceptance=SubjectContains("trip with uber")),
        "IndiGo": ParsingProfile(_with_subject_fallback(FlightExtractor())),
    }


class ProfileRegistry:
    def __init__(self, profiles: Optional[Dict[str, ParsingProfile]] = None,
                 default: Optional[ParsingProfile] = None):
        self._profiles = dict(profiles if profiles is not None else default_profiles())
        self._default = default or ParsingProfile()

    def for_merchant(self, name: str) -> ParsingProfile:
        return self._profiles.get(name, self._default)
