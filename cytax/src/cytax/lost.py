"""Assets lost rather than disposed of - a hack, a lost key, a dead chain.

A loss is not a disposal: there are no proceeds and nobody received the coins.
Under Article 20E a loss offsets gains only when it arises from a *disposal*,
so a theft does not reduce the 8% charge on its face. It still has to leave the
holdings, or the cost basis stays on the books forever and overstates what is
held.

Nor is it deductible elsewhere for a salaried individual: relief for losses
needs a trade or business, which employment income is not. The cost is
therefore recorded separately so holdings stay honest, and netted nowhere.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


@dataclass
class LostAsset:
    when: datetime
    asset: str
    quantity: Decimal
    reason: str


@dataclass
class LostLot:
    when: datetime
    asset: str
    quantity: Decimal
    eur_cost: Decimal
    reason: str


def read_lost_assets(path: Path) -> list[LostAsset]:
    rows: list[LostAsset] = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            when = datetime.fromisoformat(row["date"].strip())
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            rows.append(LostAsset(
                when=when,
                asset=row["asset"].strip(),
                quantity=Decimal(row["quantity"]),
                reason=(row.get("reason") or "").strip() or "not stated",
            ))
    return rows
