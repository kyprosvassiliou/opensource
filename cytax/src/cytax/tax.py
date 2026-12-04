"""Aggregate a FIFO run into the Article 20E figure for one tax year.

Three rules do the work, and all three are Cyprus-specific:

* The tax year is the calendar year in Nicosia local time, not UTC - a
  disposal late on 31 December UTC already belongs to the next year here.
* Losses offset gains only within the same year.  Nothing carries forward,
  so each year is aggregated from scratch.
* Mining sits outside Article 20E entirely and is reported apart, never
  netted against disposal gains.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from . import ARTICLE_20E_RATE
from .fifo import FifoResult
from .money import NICOSIA, to_cents

ZERO = Decimal("0")


@dataclass
class YearSummary:
    year: int
    proceeds: Decimal = ZERO
    cost: Decimal = ZERO
    net_gain: Decimal = ZERO
    tax_due: Decimal = ZERO
    income_by_category: dict[str, Decimal] = field(default_factory=dict)
    excluded_mining: Decimal = ZERO
    provisional: bool = False
    missing_basis_count: int = 0
    missing_basis_share: Decimal = ZERO
    unpriced_disposals: int = 0
    lost_cost: Decimal = ZERO


def _tax_year(moment) -> int:
    return moment.astimezone(NICOSIA).year


def aggregate(result: FifoResult, year: int) -> YearSummary:
    summary = YearSummary(year=year)

    in_year = [d for d in result.disposals if _tax_year(d.timestamp_utc) == year]
    # An unpriced disposal has no proceeds figure, only a cost.  Including it
    # would book a loss the venue never reported and, because Cyprus losses
    # offset same-year gains, that phantom loss would eat real gain.
    unpriced = [d for d in in_year if not d.priced]
    in_scope = [d for d in in_year if d.in_scope and d.priced]

    summary.proceeds = sum((d.eur_proceeds for d in in_scope), ZERO)
    summary.cost = sum((d.eur_cost for d in in_scope), ZERO)
    summary.net_gain = sum((d.gain for d in in_scope), ZERO)
    summary.excluded_mining = sum(
        (d.gain for d in in_year if not d.in_scope and d.priced), ZERO)
    summary.tax_due = to_cents(max(summary.net_gain, ZERO) * ARTICLE_20E_RATE)

    for item in result.income:
        if _tax_year(item.timestamp_utc) != year:
            continue
        summary.income_by_category[item.category] = (
            summary.income_by_category.get(item.category, ZERO) + item.eur_value
        )

    summary.lost_cost = sum(
        (l.eur_cost for l in result.lost if _tax_year(l.when) == year), ZERO)

    flagged = {e.fingerprint for e in result.exceptions
               if e.code == "MISSING_COST_BASIS"}
    affected = [d for d in in_scope if d.fingerprint in flagged]
    summary.missing_basis_count = len(affected)
    summary.provisional = bool(affected) or bool(unpriced)
    summary.unpriced_disposals = len(unpriced)
    gross_gain = sum((d.gain for d in in_scope if d.gain > ZERO), ZERO)
    if gross_gain > ZERO:
        summary.missing_basis_share = (
            sum((d.gain for d in affected if d.gain > ZERO), ZERO) / gross_gain
        )
    return summary
