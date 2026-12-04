"""Apply policy to the ledger and route uncertain rows to a human.

The review file is the audit trail: it records every row the engine would not
decide for itself, what it proposed, and what a human decided instead.
Corrections are keyed by fingerprint so they survive a re-export.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .models import INCOME_KINDS, Kind, Tx
from .policy import Policy, Treatment

REVIEW_COLUMNS = [
    "fingerprint", "timestamp_utc", "venue", "proposed_kind", "corrected_kind",
    "asset", "quantity", "eur_value", "raw_description",
]


@dataclass
class Decision:
    category: str
    treatment: Treatment
    is_income: bool
    zero_basis: bool


@dataclass
class Classified:
    transactions: list[Tx]
    needs_review: list[Tx]
    category: dict[str, str] = field(default_factory=dict)
    decision: dict[str, Decision] = field(default_factory=dict)


@dataclass
class OverrideReport:
    applied: int = 0
    orphaned: list[str] = field(default_factory=list)


def category_of(tx: Tx) -> str | None:
    """Policy category for an income-like row, else None."""
    if tx.kind is Kind.INTEREST:
        return "interest"
    if tx.kind is Kind.CASHBACK:
        return "cashback"
    if tx.kind is Kind.AIRDROP:
        return "airdrops"
    if tx.kind is Kind.REWARD:
        return "staking" if "stak" in tx.raw_description.lower() else "rewards"
    if tx.kind is Kind.REVERSAL:
        text = tx.raw_description.lower()
        if "cashback" in text or "rebate" in text:
            return "cashback"
        if "interest" in text:
            return "interest"
        return "staking" if "stak" in text else "rewards"
    return None


def apply_overrides(transactions: list[Tx], overrides: dict[str, Kind]) -> OverrideReport:
    """Apply human corrections in place; report any that no longer attach.

    An override that fails to re-attach means a correction silently stopped
    applying, so it is counted and surfaced rather than ignored.
    """
    report = OverrideReport()
    present = {tx.fingerprint for tx in transactions}
    for tx in transactions:
        if tx.fingerprint in overrides:
            tx.kind = overrides[tx.fingerprint]
            report.applied += 1
    report.orphaned = sorted(fp for fp in overrides if fp not in present)
    return report


def classify(ledger, policy: Policy, overrides: dict[str, Kind]) -> Classified:
    transactions = list(ledger.transactions)
    apply_overrides(transactions, overrides)

    result = Classified(transactions=transactions, needs_review=[])
    for tx in transactions:
        if tx.kind is Kind.UNKNOWN:
            result.needs_review.append(tx)
            continue
        category = category_of(tx)
        if category is None:
            continue
        treatment = policy.treatment(category)
        result.category[tx.fingerprint] = category
        result.decision[tx.fingerprint] = Decision(
            category=category,
            treatment=treatment,
            is_income=treatment is Treatment.INCOME_AT_MARKET,
            zero_basis=treatment is Treatment.REBATE_ZERO_BASIS,
        )
    return result


def write_review(path: Path, needs_review: list[Tx]) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(REVIEW_COLUMNS)
        for tx in needs_review:
            writer.writerow([
                tx.fingerprint, tx.timestamp_utc.isoformat(), tx.venue,
                tx.kind.value, "", tx.asset, str(tx.quantity),
                "" if tx.eur_value is None else str(tx.eur_value),
                tx.raw_description,
            ])


def read_overrides(path: Path) -> dict[str, Kind]:
    path = Path(path)
    if not path.exists():
        return {}
    overrides: dict[str, Kind] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            corrected = (row.get("corrected_kind") or "").strip()
            if corrected:
                overrides[row["fingerprint"].strip()] = Kind(corrected)
    return overrides
