"""XRP Ledger account history, as exported from a public explorer.

The ledger is public, so this costs nothing and needs no account.  Produce the
file with the explorer's account transactions endpoint and convert drops to XRP:

    https://api.xrpscan.com/api/v1/account/<address>/transactions

Only movements are recorded here.  The chain prices nothing, so these rows
carry no euro value - which is correct: a transfer between your own wallets is
not a disposal and needs no valuation.  Their job is to let an outgoing leg at
an exchange match the incoming leg here, so the lots carry across instead of
being booked as a sale and a fresh purchase.
"""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from ..fingerprint import fingerprint
from ..models import Kind, Tx
from ..money import to_decimal

VENUE = "ledger"
HEADER = ["timestamp_utc", "direction", "asset", "quantity", "fee_xrp", "tx_hash"]
DIRECTIONS = {"IN": Kind.TRANSFER_IN, "OUT": Kind.TRANSFER_OUT}


def matches(header: list[str]) -> bool:
    return [h.strip() for h in header] == HEADER


def parse(path: Path) -> list[Tx]:
    path = Path(path)
    rows: list[Tx] = []
    seen: dict[tuple, int] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            direction = (row.get("direction") or "").strip().upper()
            if direction not in DIRECTIONS:
                continue
            kind = DIRECTIONS[direction]
            asset = (row["asset"] or "").strip()
            quantity = to_decimal(row["quantity"])
            timestamp = datetime.fromisoformat(row["timestamp_utc"].strip())
            identity = {
                "timestamp_utc": timestamp.isoformat(),
                "venue": VENUE,
                "kind": kind.value,
                "asset": asset,
                "quantity": str(quantity),
                "description": direction,
            }
            key = tuple(sorted(identity.items()))
            occurrence = seen.get(key, 0)
            seen[key] = occurrence + 1
            rows.append(Tx(
                timestamp_utc=timestamp, venue=VENUE, kind=kind, asset=asset,
                quantity=quantity, counter_asset=None, counter_quantity=None,
                eur_value=None, eur_fee=to_decimal("0"),
                source_file=path.name, source_row=index,
                raw_description=f"XRPL {direction}",
                external_id=(row.get("tx_hash") or "").strip() or None,
                fingerprint=fingerprint(identity, occurrence),
            ))
    return rows
