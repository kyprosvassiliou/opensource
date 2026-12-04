"""Read staking reward valuations out of a Revolut PDF statement.

Revolut's CSV export leaves Price, Value and Fees empty on staking and learn
rewards, but its PDF statement prices every receipt: date, symbol, units, unit
price and received value, in euro.  That is Revolut's own valuation, which is
what a tax authority would expect to see, and it needs no price feed.

This module parses text, not PDFs.  Extract the text first:

    pdftotext -layout Revolut-dec-2026.pdf revolut.txt

so the engine itself stays free of binary dependencies and stays testable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

#: 27.09.24          ADA        0.06482      EUR0.37     EUR0.02      EUR0.01
ROW = re.compile(
    r"^\s*(\d{2})\.(\d{2})\.(\d{2})\s+"          # receipt date
    r"([A-Z0-9]{2,10})\s+"                        # symbol
    r"([\d.]+)\s+"                                # units received
    r"€([\d.,]+)\s+"                         # unit price
    r"€([\d.,]+)\s+"                         # received value
    r"€([\d.,]+)\s*$",                       # fees
    re.MULTILINE,
)


#: Only these two tables are rewards.  The sales and acquisitions tables in the
#: same statement share the column shape exactly, so reading the whole document
#: would sweep every trade into the income figure.
REWARD_SECTIONS = (
    "Transaction statement (only acquisitions via Learn & Earn)",
    "Transaction statement (only acquisitions via Staking)",
)
SECTION_START = re.compile(r"^Transaction statement \(.*\)\s*$|^Information about ",
                           re.MULTILINE)


@dataclass(frozen=True)
class RewardValue:
    receipt_date: date
    asset: str
    units: Decimal
    unit_price_eur: Decimal
    value_eur: Decimal
    fee_eur: Decimal

    @property
    def computed_value_eur(self) -> Decimal:
        """Units times unit price, without Revolut's rounding to cents."""
        return self.units * self.unit_price_eur


def _money(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _reward_sections(text: str) -> list[str]:
    """Return just the Learn & Earn and Staking tables."""
    marks = [m.start() for m in SECTION_START.finditer(text)] + [len(text)]
    chunks = []
    for start, end in zip(marks, marks[1:]):
        chunk = text[start:end]
        heading = chunk.splitlines()[0].strip()
        if heading in REWARD_SECTIONS:
            chunks.append(chunk)
    return chunks


def extract_reward_values(text: str) -> list[RewardValue]:
    rows: list[RewardValue] = []
    sections = _reward_sections(text)
    scope = "\n".join(sections) if sections else text
    for match in ROW.finditer(scope):
        day, month, year, asset, units, unit_price, value, fee = match.groups()
        rows.append(RewardValue(
            receipt_date=date(2000 + int(year), int(month), int(day)),
            asset=asset,
            units=Decimal(units),
            unit_price_eur=_money(unit_price),
            value_eur=_money(value),
            fee_eur=_money(fee),
        ))
    return rows


def to_overlay_rows(values: list[RewardValue], use_computed: bool = False):
    """Rows for reward_values.csv, keyed the way the overlay matches them."""
    for row in values:
        yield {
            "date": row.receipt_date.isoformat(),
            "asset": row.asset,
            "quantity": str(row.units),
            "eur_value": str(row.computed_value_eur if use_computed else row.value_eur),
            "eur_fee": str(row.fee_eur),
        }
