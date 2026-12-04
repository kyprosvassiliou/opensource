"""Command line entry point."""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from . import FIRST_ARTICLE_20E_YEAR
from .classify import classify, read_overrides
from .fifo import run_fifo
from .ingest import load_statements
from .lost import read_lost_assets
from .overlay import apply_reward_values, read_reward_values
from .policy import CATEGORIES, Policy
from .reports import completeness, write_all
from .sensitivity import sensitivity
from .tax import aggregate
from .transfers import match_transfers


def _read_opening_balances(path: Path | None):
    if not path:
        return []
    import csv
    from datetime import datetime
    from decimal import Decimal

    from .models import Lot

    lots = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            lots.append(Lot(
                acquired_utc=datetime.fromisoformat(row["acquisition_date"]),
                asset=row["asset"].strip(),
                quantity=Decimal(row["quantity"]),
                eur_cost=Decimal(row["eur_cost"]),
                origin_fingerprint=f"opening:{row.get('source_note', '').strip()}",
                asserted=True,
            ))
    return lots


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cytax", description="Cyprus Article 20E crypto tax engine")
    parser.add_argument("--statements", required=True, type=Path)
    parser.add_argument("--year", required=True, type=int)
    parser.add_argument("--policy", default=Path("policy.toml"), type=Path)
    parser.add_argument("--review", type=Path, default=None,
                        help="review.csv holding human corrections to re-apply")
    parser.add_argument("--opening-balances", type=Path, default=None)
    parser.add_argument("--lost", type=Path, default=None,
                        help="assets lost rather than disposed of "
                             "(date,asset,quantity,reason)")
    parser.add_argument("--reward-values", type=Path, default=None,
                        help="euro valuations for rewards the CSV leaves blank "
                             "(see cytax.tools.reward_values)")
    parser.add_argument("--outdir", required=True, type=Path)
    parser.add_argument("--transfer-window-days", type=int, default=120,
                        help="how long a round trip to an external wallet may take")
    parser.add_argument("--transfer-tolerance", type=Decimal, default=Decimal("0.10"),
                        help="fraction of a transfer that may be lost in transit")
    parser.add_argument("--final", action="store_true",
                        help="drop the PROVISIONAL stamp (only for a complete year)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.year < FIRST_ARTICLE_20E_YEAR:
        print(f"error: Article 20E applies from {FIRST_ARTICLE_20E_YEAR}. "
              f"Disposals in {args.year} fell under the previous regime, where the "
              "trading-versus-investment question decided the treatment, so this "
              "engine cannot price that year.", file=sys.stderr)
        return 1

    try:
        policy = Policy.load(args.policy)
        ledger = load_statements(args.statements)
        overrides = read_overrides(args.review) if args.review else {}
        classified = classify(ledger, policy, overrides)
        overlay_report = None
        if args.reward_values:
            overlay_report = apply_reward_values(
                classified.transactions, read_reward_values(args.reward_values))
    except Exception as error:  # parse or configuration failure
        print(f"error: {error}", file=sys.stderr)
        return 1

    transfers = match_transfers(classified.transactions,
                                window_days=args.transfer_window_days,
                                tolerance=args.transfer_tolerance)
    opening = _read_opening_balances(args.opening_balances)
    lost = read_lost_assets(args.lost) if args.lost else []
    result = run_fifo(classified.transactions, opening_balances=opening,
                      transfers=transfers, decisions=classified.decision,
                      lost_assets=lost)
    summary = aggregate(result, args.year)
    rows = sensitivity(classified, args.year, list(CATEGORIES), policy=policy,
                       transfers=transfers, opening_balances=opening)
    report = completeness(ledger, classified, result)
    write_all(args.outdir, summary, result, ledger, classified, rows, report,
              final=args.final, policy=policy)

    if overlay_report is not None:
        print(f"reward values: {overlay_report.filled} filled, "
              f"{overlay_report.unmatched} still unvalued, "
              f"{overlay_report.unused} unused from the overlay")
    print((args.outdir / "article20e_summary.txt").read_text())
    if ledger.accounting.unrecognised_files:
        print("error: no parser claimed "
              f"{', '.join(ledger.accounting.unrecognised_files)} - a venue in "
              "the statements folder was not loaded", file=sys.stderr)
        return 2
    if report.unaccounted != 0:
        print(f"error: {report.unaccounted} input rows unaccounted for; "
              "see completeness.txt", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
