"""Gate A: reproduce the figures Koinly reports, from the same venue set.

Koinly's own settings were read from the portfolio on 2026-12-02: base currency
EUR, home country Cyprus, cost basis FIFO, wallet-based cost tracking off, tax
year 1 Jan - 31 Dec, timezone Asia/Nicosia.  Income toggles all on; "treat other
gains as capital gains" and "treat cashbacks as zero-cost deposits" both off.
The shipped policy.toml mirrors that, so the comparison is like for like.

The gate needs a *complete, current* export set covering exactly the wallets
Koinly holds.  Point CYTAX_GATE_STATEMENTS at that directory to run it.  It is
skipped rather than relaxed when the data is not there: a tolerance widened to
make a gate pass measures nothing.
"""
import os
from decimal import Decimal
from pathlib import Path

import pytest

from cytax.classify import classify
from cytax.fifo import run_fifo
from cytax.ingest import load_statements
from cytax.policy import Policy
from cytax.tax import aggregate
from cytax.transfers import match_transfers

KOINLY_CAPITAL_GAINS = Decimal("734")
KOINLY_INCOME = Decimal("62")
KOINLY_OTHER_GAINS = Decimal("0")
TOLERANCE = Decimal("1")

STATEMENTS = os.environ.get("CYTAX_GATE_STATEMENTS")


def run(statements: Path):
    ledger = load_statements(statements)
    classified = classify(ledger, Policy.load(Path("policy.toml")), {})
    transfers = match_transfers(classified.transactions)
    result = run_fifo(classified.transactions, transfers=transfers,
                      decisions=classified.decision)
    return aggregate(result, 2026), result


@pytest.mark.gate
@pytest.mark.skipif(not STATEMENTS,
                    reason="set CYTAX_GATE_STATEMENTS to a complete 2026 export set")
def test_engine_reproduces_koinly_2026_capital_gains():
    summary, _ = run(Path(STATEMENTS))
    assert abs(summary.net_gain - KOINLY_CAPITAL_GAINS) <= TOLERANCE


@pytest.mark.gate
@pytest.mark.skipif(not STATEMENTS,
                    reason="set CYTAX_GATE_STATEMENTS to a complete 2026 export set")
def test_engine_reproduces_koinly_2026_income():
    summary, _ = run(Path(STATEMENTS))
    total = sum(summary.income_by_category.values(), Decimal("0"))
    assert abs(total - KOINLY_INCOME) <= TOLERANCE


@pytest.mark.gate
@pytest.mark.skipif(not STATEMENTS,
                    reason="set CYTAX_GATE_STATEMENTS to a complete 2026 export set")
def test_no_rows_are_unaccounted_for_in_the_gate_run():
    from cytax.reports import completeness
    ledger = load_statements(Path(STATEMENTS))
    classified = classify(ledger, Policy.load(Path("policy.toml")), {})
    result = run_fifo(classified.transactions,
                      transfers=match_transfers(classified.transactions),
                      decisions=classified.decision)
    assert completeness(ledger, classified, result).unaccounted == 0
