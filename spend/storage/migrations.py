"""One-off fixes to data saved by older versions. Each is safe to run on every start."""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from spend.domain.merchants import LEGACY_OTHERS_NAME
from spend.parsing.merchant_name import UnknownMerchantNamer
from spend.storage.repository import TransactionRepository


def relabel_legacy_others(repository: TransactionRepository,
                          namer: Optional[UnknownMerchantNamer] = None) -> int:
    """Older versions saved every unlisted merchant as "Others", with the sender's
    display name in `vendor`. Give each row its own merchant name ("Anthropic",
    "IntrCity" ...). Returns how many rows changed."""
    namer = namer or UnknownMerchantNamer()
    rows = repository.all()
    changed = 0
    for i, tx in enumerate(rows):
        if tx.merchant != LEGACY_OTHERS_NAME:
            continue
        domain = tx.sender.split("@")[-1].lower() if "@" in tx.sender else ""
        display = "" if tx.vendor.lower() == domain else tx.vendor
        name = namer.name(display, domain, tx.subject)
        vendor = "" if tx.vendor and name.lower() in tx.vendor.lower() else tx.vendor
        rows[i] = replace(tx, merchant=name, vendor=vendor)
        changed += 1
    if changed:
        repository.replace_all(rows)
    return changed
