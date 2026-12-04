"""Revolut Crypto statement parser.

Header: Symbol,Type,Quantity,Price,Value,Fees,Date
Amounts carry a euro symbol; dates are Nicosia-local in the long US form.
"""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from ..fingerprint import fingerprint
from ..models import Kind, Tx
from ..money import local_to_utc, to_decimal

VENUE = "revolut"
HEADER = ["Symbol", "Type", "Quantity", "Price", "Value", "Fees", "Date"]
DATE_FORMAT = "%b %d, %Y, %I:%M:%S %p"

KIND_MAP = {
    "Buy": Kind.BUY,
    "Sell": Kind.SELL,
    "Staking reward": Kind.REWARD,
    "Learn reward": Kind.REWARD,
    "Stake": Kind.NON_EVENT,
    "Unstake": Kind.NON_EVENT,
    "Send": Kind.TRANSFER_OUT,
    "Receive": Kind.TRANSFER_IN,
    "Payment": Kind.SPEND,
}


class UnknownKindError(Exception):
    """A Type value this parser has never seen.

    Deliberately fatal: unmapped Revolut Types are few, and guessing one
    would silently misstate the tax figure.
    """


def matches(header: list[str]) -> bool:
    return [h.strip() for h in header] == HEADER


def parse(path: Path) -> list[Tx]:
    path = Path(path)
    rows: list[Tx] = []
    seen: dict[tuple, int] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            if not (row.get("Symbol") or "").strip():
                continue
            raw_type = (row["Type"] or "").strip()
            if raw_type not in KIND_MAP:
                raise UnknownKindError(
                    f"{path.name} row {index}: unmapped Revolut Type {raw_type!r}"
                )
            kind = KIND_MAP[raw_type]
            asset = row["Symbol"].strip()
            quantity = to_decimal(row["Quantity"])
            timestamp = local_to_utc(datetime.strptime(row["Date"].strip(), DATE_FORMAT))
            identity = {
                "timestamp_utc": timestamp.isoformat(),
                "venue": VENUE,
                "kind": kind.value,
                "asset": asset,
                "quantity": str(quantity),
                "description": raw_type,
            }
            key = tuple(sorted(identity.items()))
            occurrence = seen.get(key, 0)
            seen[key] = occurrence + 1
            rows.append(
                Tx(
                    timestamp_utc=timestamp,
                    venue=VENUE,
                    kind=kind,
                    asset=asset,
                    quantity=quantity,
                    counter_asset=None,
                    counter_quantity=None,
                    eur_value=to_decimal(row["Value"], blank=None),
                    eur_fee=to_decimal(row["Fees"]),
                    source_file=path.name,
                    source_row=index,
                    raw_description=raw_type,
                    external_id=None,
                    fingerprint=fingerprint(identity, occurrence),
                )
            )
    return rows
