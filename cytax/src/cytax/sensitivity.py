"""What each undecided treatment choice actually costs.

Nobody can settle the treatment of cashback and rewards until the Cyprus Tax
Department publishes guidance.  Rather than hard-code a guess, the engine runs
every combination and reports the resulting figures, so the question put to an
accountant is "which of these" rather than an abstraction.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import product

from .classify import Classified, Decision, category_of
from .fifo import run_fifo
from .policy import Policy, Treatment
from .tax import aggregate

ZERO = Decimal("0")


@dataclass
class SensitivityRow:
    policy_combination: dict[str, Treatment]
    net_gain: Decimal
    tax_due: Decimal
    total_income: Decimal


def _decisions_for(classified: Classified, policy: Policy) -> dict[str, Decision]:
    decisions: dict[str, Decision] = {}
    for tx in classified.transactions:
        category = category_of(tx)
        if category is None:
            continue
        treatment = policy.treatment(category)
        decisions[tx.fingerprint] = Decision(
            category=category,
            treatment=treatment,
            is_income=treatment is Treatment.INCOME_AT_MARKET,
            zero_basis=treatment is Treatment.REBATE_ZERO_BASIS,
        )
    return decisions


def sensitivity(
    classified: Classified,
    year: int,
    categories: list[str],
    policy: Policy,
    transfers=None,
    opening_balances=None,
) -> list[SensitivityRow]:
    rows: list[SensitivityRow] = []
    for combination in product(Treatment, repeat=len(categories)):
        variant = policy
        chosen: dict[str, Treatment] = {}
        for category, treatment in zip(categories, combination):
            variant = variant.with_treatment(category, treatment)
            chosen[category] = treatment
        result = run_fifo(
            list(classified.transactions),
            opening_balances=list(opening_balances or []),
            transfers=transfers,
            decisions=_decisions_for(classified, variant),
        )
        summary = aggregate(result, year)
        rows.append(SensitivityRow(
            policy_combination=chosen,
            net_gain=summary.net_gain,
            tax_due=summary.tax_due,
            total_income=sum(summary.income_by_category.values(), ZERO),
        ))
    return rows
