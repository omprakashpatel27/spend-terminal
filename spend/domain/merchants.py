"""Merchant catalog: the single source of truth for every known merchant.

Adding a merchant means adding one Merchant(...) line here (and, optionally, a
parsing profile in spend/parsing/profiles.py). Nothing else needs to change.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

FOOD = "Food & Grocery"
SHOPPING = "Shopping"
TRAVEL = "Travel"
OTHER = "Other"

SECTION_COLORS: Dict[str, str] = {
    FOOD: "#f97316",
    SHOPPING: "#3b82f6",
    TRAVEL: "#8b5cf6",
    OTHER: "#94a3b8",
}


@dataclass(frozen=True)
class Merchant:
    name: str
    symbol: str
    color: str
    section: str
    domains: Tuple[str, ...] = ()
    keywords: Tuple[str, ...] = ()
    # Brand words are only trusted on emails that carry an invoice PDF; some
    # brands ("uber", "indigo") are too common in ordinary text to use that way.
    match_brand: bool = True


# Before each unlisted merchant got its own name, they were all saved as this one.
LEGACY_OTHERS_NAME = "Others"

# Colours handed out to merchants that are not in the catalog.
DISCOVERED_COLORS: Tuple[str, ...] = (
    "#38bdf8", "#f472b6", "#a3e635", "#fb7185", "#c084fc", "#2dd4bf", "#facc15",
    "#60a5fa", "#f97316", "#34d399", "#e879f9", "#fbbf24", "#818cf8", "#4ade80",
)

DEFAULT_MERCHANTS: Tuple[Merchant, ...] = (
    # Food & grocery
    Merchant("Swiggy", "SWGY", "#fc8019", FOOD,
             ("swiggy.in", "swiggy.com", "swiggystores.com", "swiggygenie.com"), ("swiggy",)),
    Merchant("Swiggy Dineout", "SDIN", "#fdba74", FOOD, (), ("dineout",), match_brand=False),
    Merchant("Instamart", "INST", "#22c55e", FOOD, ("instamart.in",), ("instamart",)),
    Merchant("BigBasket", "BBSK", "#84cc16", FOOD,
             ("bigbasket.com", "bigbasket.in"), ("bigbasket",)),
    Merchant("Zomato", "ZOMT", "#ef4444", FOOD,
             ("zomato.com", "zomato.in", "zomato.email"), ("zomato",)),
    Merchant("Eatclub", "EATC", "#f97316", FOOD, ("eatclub.in", "eatclub.com"), ("eatclub",)),
    Merchant("Dominos", "DOMN", "#3b82f6", FOOD,
             ("dominos.co.in", "dominos.in", "dominos.com"), ("dominos",)),
    Merchant("Amul", "AMUL", "#facc15", FOOD, ("amul.coop", "amul.com"), ("amul",)),
    Merchant("EatSure", "ESUR", "#14b8a6", FOOD, ("eatsure.com",), ("eatsure",)),
    Merchant("Blinkit", "BLNK", "#a3e635", FOOD,
             ("blinkit.com", "blinkit.in", "blinkitmail.com", "grofers.com", "blinkit.co"),
             ("blinkit", "grofers")),
    Merchant("Zepto", "ZPTO", "#a78bfa", FOOD,
             ("zepto.co.in", "zeptonow.com", "zepto.in", "zepto.email"), ("zepto",)),
    # Shopping
    Merchant("Amazon", "AMZN", "#f59e0b", SHOPPING,
             ("amazon.in", "amazon.com", "amazon.co.uk"), ("amazon",)),
    Merchant("Flipkart", "FKRT", "#2563eb", SHOPPING,
             ("flipkart.com", "flipkartmail.com", "flipkart.net"), ("flipkart",)),
    Merchant("Myntra", "MYNT", "#ec4899", SHOPPING, ("myntra.com", "myntra.email"), ("myntra",)),
    Merchant("Jabong", "JBNG", "#c084fc", SHOPPING, ("jabong.com",), ("jabong",)),
    Merchant("Sirphire", "SRPH", "#8b5cf6", SHOPPING, ("sirphire.com",), ("sirphire",)),
    Merchant("Everanta", "EVRN", "#06b6d4", SHOPPING, ("everanta.in",), ("everanta",)),
    Merchant("Lenskart", "LNSK", "#0ea5e9", SHOPPING, ("lenskart.com",), ("lenskart",)),
    Merchant("Woohoo", "WHOO", "#fb7185", SHOPPING, ("woohoo.in",), ("woohoo",)),
    Merchant("Customchics", "CSTC", "#64748b", SHOPPING, ("ithinklogistics.com",), ("customchics",)),
    # Travel
    Merchant("MakeMyTrip", "MMT", "#be123c", TRAVEL,
             ("makemytrip.com", "mmt.email"), ("makemytrip",)),
    Merchant("Agoda", "AGOD", "#7c3aed", TRAVEL, ("agoda.com",), ("agoda",)),
    Merchant("IndiGo", "INDG", "#1e40af", TRAVEL,
             ("goindigo.in", "indigo.in"), ("indigo",), match_brand=False),
    Merchant("EaseMyTrip", "EMT", "#0891b2", TRAVEL, ("easemytrip.com",), ("easemytrip",)),
    Merchant("Uber", "UBER", "#276ef1", TRAVEL, ("uber.com",), ("uber",), match_brand=False),
)

# Subject phrases that name a merchant more precisely than the sender does
# (Swiggy sends Dineout and Instamart mail from its own domain).
DEFAULT_SUBJECT_RULES: Tuple[Tuple[str, str], ...] = (
    ("trip with uber", "Uber"),
    ("dineout", "Swiggy Dineout"),
    ("instamart", "Instamart"),
)


class MerchantCatalog:
    """Read-only lookup over the known merchants."""

    def __init__(self, merchants: Iterable[Merchant],
                 subject_rules: Iterable[Tuple[str, str]] = ()):
        self._merchants: List[Merchant] = list(merchants)
        self._by_name: Dict[str, Merchant] = {m.name: m for m in self._merchants}
        self._symbols = {m.symbol for m in self._merchants}
        self._discovered: Dict[str, Merchant] = {}
        self._lock = threading.Lock()
        self.subject_rules: Tuple[Tuple[str, str], ...] = tuple(subject_rules)

    def __iter__(self):
        return iter(self._merchants)

    @property
    def names(self) -> List[str]:
        return [m.name for m in self._merchants]

    def get(self, name: str) -> Merchant:
        """The catalog merchant, or one made up on the spot for a merchant found in
        mail (e.g. "Anthropic"): section "Other", its own ticker and colour."""
        known = self._by_name.get(name)
        if known is not None:
            return known
        with self._lock:
            merchant = self._discovered.get(name)
            if merchant is None:
                merchant = Merchant(name, self._new_symbol(name), _color_for(name), OTHER,
                                    match_brand=False)
                self._discovered[name] = merchant
                self._symbols.add(merchant.symbol)
            return merchant

    def is_known(self, name: str) -> bool:
        return name in self._by_name

    def _new_symbol(self, name: str) -> str:
        words = re.findall(r"[A-Z0-9]+", name.upper())
        # One word: its first letters (ANTH). Several: first initial + the rest (GPLA, RBRO).
        letters = (words[0] if len(words) == 1 else words[0][0] + "".join(words[1:])) if words else "MRCH"
        base = letters[:4].ljust(3, "X")
        if base not in self._symbols:
            return base
        for i in range(2, 100):
            candidate = base[:3] + str(i) if i < 10 else base[:2] + str(i)
            if candidate not in self._symbols:
                return candidate
        return base

    def by_domain(self, domain: str) -> Optional[Merchant]:
        domain = (domain or "").lower()
        if not domain:
            return None
        for merchant in self._merchants:
            if any(domain == d or domain.endswith("." + d) for d in merchant.domains):
                return merchant
        return None

    def sections(self) -> Dict[str, List[str]]:
        result: Dict[str, List[str]] = {}
        for merchant in self._merchants:
            result.setdefault(merchant.section, []).append(merchant.name)
        return result


def default_catalog() -> MerchantCatalog:
    return MerchantCatalog(DEFAULT_MERCHANTS, DEFAULT_SUBJECT_RULES)


def _color_for(name: str) -> str:
    """Stable colour per name, so a merchant keeps its colour between visits."""
    digest = int(hashlib.md5(name.lower().encode("utf-8")).hexdigest(), 16)
    return DISCOVERED_COLORS[digest % len(DISCOVERED_COLORS)]
