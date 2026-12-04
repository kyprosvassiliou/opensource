"""Decimal and timestamp helpers shared by the parsers.

Every monetary value in this package is a Decimal.  Venue exports vary in how
they present them (euro symbols, thousands separators, absurd precision), so
normalisation happens once, here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from . import TAX_TIMEZONE

NICOSIA = ZoneInfo(TAX_TIMEZONE)
CENTS = Decimal("0.01")


def to_decimal(raw: str | None, blank: Decimal | None = Decimal("0")) -> Decimal | None:
    """Parse a venue-formatted amount into a Decimal.

    ``blank`` is what an empty cell means.  It defaults to zero, but callers
    that must distinguish "stated as nothing" from "not stated at all" pass
    None - Revolut leaves Price/Value/Fees empty on staking rewards, and
    reading those as EUR 0.00 would value real income at nothing.
    """
    if raw is None:
        return blank
    text = str(raw).strip()
    if not text:
        return blank
    for junk in ("€", "$", "£", " ", " "):
        text = text.replace(junk, "")
    text = _normalise_separators(text)
    if text in {"-", "--"}:
        return blank
    return Decimal(text)


def _normalise_separators(text: str) -> str:
    """Resolve ',' as either a thousands separator or a decimal comma.

    Stripping commas unconditionally reads a European '1,5' as 15.  The rule:
    if both separators appear, the rightmost one is the decimal point; if only
    commas appear, a single comma with 1-2 trailing digits is a decimal comma,
    anything else is a thousands separator.
    """
    has_dot, has_comma = "." in text, "," in text
    if has_dot and has_comma:
        if text.rfind(",") > text.rfind("."):
            return text.replace(".", "").replace(",", ".")
        return text.replace(",", "")
    if has_comma:
        head, _, tail = text.rpartition(",")
        if text.count(",") == 1 and 0 < len(tail) <= 2:
            return f"{head}.{tail}"
        return text.replace(",", "")
    return text


def to_cents(value: Decimal) -> Decimal:
    """Round a euro amount to 2 dp, half up."""
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)


def local_to_utc(naive: datetime) -> datetime:
    """Interpret a venue-local naive timestamp as Nicosia time, return UTC."""
    return naive.replace(tzinfo=NICOSIA).astimezone(timezone.utc)
