"""Canonical data model shared by every stage of the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum


class Kind(str, Enum):
    """The engine's own vocabulary, not any venue's."""

    BUY = "BUY"
    SELL = "SELL"
    SWAP = "SWAP"
    SPEND = "SPEND"
    GIFT = "GIFT"
    REWARD = "REWARD"
    INTEREST = "INTEREST"
    CASHBACK = "CASHBACK"
    AIRDROP = "AIRDROP"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"
    MINING = "MINING"
    REVERSAL = "REVERSAL"
    NON_EVENT = "NON_EVENT"
    UNKNOWN = "UNKNOWN"


DISPOSAL_KINDS = frozenset({Kind.SELL, Kind.SWAP, Kind.SPEND, Kind.GIFT})
INCOME_KINDS = frozenset({Kind.REWARD, Kind.INTEREST, Kind.CASHBACK, Kind.AIRDROP})


def _reject_floats(obj, names: tuple[str, ...]) -> None:
    for name in names:
        value = getattr(obj, name)
        if isinstance(value, float):
            raise TypeError(
                f"{type(obj).__name__}.{name} must be Decimal, not float; "
                "binary floats cannot represent money exactly"
            )


@dataclass
class Tx:
    timestamp_utc: datetime
    venue: str
    kind: Kind
    asset: str
    quantity: Decimal
    counter_asset: str | None
    counter_quantity: Decimal | None
    eur_value: Decimal | None
    eur_fee: Decimal
    source_file: str
    source_row: int
    raw_description: str
    external_id: str | None
    fingerprint: str

    def __post_init__(self) -> None:
        _reject_floats(self, ("quantity", "counter_quantity", "eur_value", "eur_fee"))


@dataclass
class Lot:
    acquired_utc: datetime
    asset: str
    quantity: Decimal
    eur_cost: Decimal
    origin_fingerprint: str
    asserted: bool = False
    in_scope: bool = True

    def __post_init__(self) -> None:
        _reject_floats(self, ("quantity", "eur_cost"))


@dataclass
class Disposal:
    timestamp_utc: datetime
    asset: str
    quantity: Decimal
    eur_proceeds: Decimal
    eur_fee: Decimal
    matched: list[tuple[Lot, Decimal]]
    eur_cost: Decimal
    gain: Decimal
    in_scope: bool = True
    priced: bool = True
    fingerprint: str = ""

    def __post_init__(self) -> None:
        _reject_floats(self, ("quantity", "eur_proceeds", "eur_fee", "eur_cost", "gain"))


@dataclass
class IncomeItem:
    timestamp_utc: datetime
    category: str
    asset: str
    quantity: Decimal
    eur_value: Decimal
    fingerprint: str

    def __post_init__(self) -> None:
        _reject_floats(self, ("quantity", "eur_value"))


@dataclass
class ExceptionRow:
    code: str
    fingerprint: str
    detail: str


# The plan's Task 7 refers to this type as ``Exception_``; keep that name
# working so later tasks can use either spelling.
Exception_ = ExceptionRow
