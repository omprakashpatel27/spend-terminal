"""Names a merchant that is not in the catalog, from the email that billed you.

"Anthropic, PBC <invoice+statements@mail.anthropic.com>"   -> "Anthropic"
"<noreply@intrcity.com>", subject "IntrCity SmartBus ..."  -> "IntrCity"
"<ticketadmin@irctc.co.in>", subject "... on IRCTC ..."    -> "IRCTC"
"""

from __future__ import annotations

import re
from typing import List

# Words that make a display name useless as a brand ("Support", "no-reply" ...).
GENERIC_NAME_WORDS = {
    "noreply", "no-reply", "no_reply", "donotreply", "do-not-reply", "notification",
    "notifications", "alerts", "alert", "info", "mailer", "admin", "support", "team",
    "customer", "service", "services", "billing", "receipts", "orders", "help", "hello",
}
# Trailing corporate / department words dropped from a display name.
TRAILING_NOISE = re.compile(
    r"(?:[\s,]+(?:pbc|inc\.?|llc|ltd\.?|limited|pvt\.?|private|corp\.?|co\.?|gmbh|plc|"
    r"care|support|team|billing|payments?|receipts?|orders?|notifications?|india|in))+$",
    re.I,
)
# Labels that are mail infrastructure, not the brand, in "mail.anthropic.com".
MAIL_SUBDOMAINS = {"mail", "email", "e", "m", "em", "mailer", "news", "info", "noreply",
                   "notifications", "notify", "send", "mg", "smtp", "accounts", "billing"}
SECOND_LEVEL = {"co", "ac", "gov", "org", "net", "edu", "com", "nic", "res", "gen", "firm"}
MAX_LEN = 40


class UnknownMerchantNamer:
    def name(self, display_name: str, domain: str, subject: str = "") -> str:
        name = self._from_display_name(display_name) or self._from_domain(domain)
        if not name:
            return "Unknown merchant"
        return self._cased_like_subject(name, subject)[:MAX_LEN]

    # ---- display name
    def _from_display_name(self, display_name: str) -> str:
        name = re.sub(r"\s+", " ", (display_name or "").replace('"', "")).strip()
        if not name or "@" in name:
            return ""
        name = TRAILING_NOISE.sub("", name).strip(" ,-|·")
        words = re.findall(r"[a-z0-9_-]+", name.lower())
        if not words or all(w in GENERIC_NAME_WORDS for w in words):
            return ""
        return name

    # ---- domain
    def _from_domain(self, domain: str) -> str:
        labels: List[str] = [l for l in (domain or "").lower().split(".") if l]
        if len(labels) < 2:
            return labels[0].capitalize() if labels else ""
        labels = labels[:-1]                                  # drop TLD: com / in / email
        if len(labels) >= 2 and labels[-1] in SECOND_LEVEL:   # co.in, ac.in
            labels = labels[:-1]
        brand = labels[-1]
        if brand in MAIL_SUBDOMAINS and len(labels) >= 2:
            brand = labels[-2]
        return brand.upper() if len(brand) <= 4 else brand.capitalize()   # iitb -> IITB

    # ---- casing
    @staticmethod
    def _cased_like_subject(name: str, subject: str) -> str:
        """Prefer the brand's own spelling when the subject contains it."""
        if " " in name or not subject:
            return name
        match = re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", subject, re.I)
        return match.group(0) if match else name
