"""Fill in euro values the CSV export does not state.

Revolut leaves Price, Value and Fees empty on staking and learn rewards in its
CSV, but prices every one of them in its PDF statement.  That is Revolut's own
valuation, so it is preferable to any third-party price - and it needs no
network access.

Extract it once:

    pdftotext -layout Revolut-dec-2026.pdf revolut.txt
    python -m cytax.tools.reward_values revolut.txt reward_values.csv

then pass ``--reward-values reward_values.csv``.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from .money import NICOSIA


@dataclass
class OverlayReport:
    filled: int = 0
    unmatched: int = 0
    unused: int = 0


def read_reward_values(path: Path) -> dict[tuple[str, str, str], tuple[Decimal, Decimal]]:
    values: dict[tuple[str, str, str], tuple[Decimal, Decimal]] = {}
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (row["date"].strip(), row["asset"].strip(),
                   str(Decimal(row["quantity"])))
            values[key] = (Decimal(row["eur_value"]), Decimal(row.get("eur_fee") or "0"))
    return values


def apply_reward_values(transactions, values) -> OverlayReport:
    """Fill ``eur_value`` where the venue stated none. Never overwrites."""
    report = OverlayReport()
    used: set[tuple[str, str, str]] = set()
    for tx in transactions:
        if tx.eur_value is not None:
            continue
        local = tx.timestamp_utc.astimezone(NICOSIA).date()
        # The PDF's receipt date and the CSV timestamp can sit a day apart, so
        # the neighbouring days are tried after an exact match fails.  Asset and
        # quantity must still agree exactly, and each entry is used only once.
        candidates = [local, local - timedelta(days=1), local + timedelta(days=1)]
        key = next((k for k in ((d.isoformat(), tx.asset, str(tx.quantity))
                                for d in candidates)
                    if k in values and k not in used), None)
        if key is not None:
            value, fee = values[key]
            tx.eur_value = value
            tx.eur_fee = fee
            used.add(key)
            report.filled += 1
        else:
            report.unmatched += 1
    report.unused = len(set(values) - used)
    return report
