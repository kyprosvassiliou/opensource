"""Output writers and the completeness gate.

The gate exists because of how this project's data actually failed in the
wild: not through bad arithmetic, but through a venue nobody noticed was
never loaded.  Every input row must therefore end in exactly one bucket, and
the run fails loudly if any row cannot be placed.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .classify import REVIEW_COLUMNS, write_review
from .dashboard import write_dashboard
from .models import Kind
from .money import to_cents
from .tax import _tax_year

ZERO = Decimal("0")

ETORO_STANDING_NOTE = (
    "STANDING NOTE: eToro is deliberately out of scope. Those positions were "
    "sold for cash in 2024-25, before Article 20E, so nothing carries into the "
    "Revolut lots. Positions still held on eToro are unrealised. Before any of "
    "them is sold, an eToro parser must exist or that disposal will have no "
    "cost basis."
)

#: Rows that produced no holding and no event, by design.
EXCLUDED_KINDS = {Kind.NON_EVENT}


@dataclass
class CompletenessReport:
    rows_read: int = 0
    processed: int = 0
    excluded_with_reason: int = 0
    in_exceptions: int = 0
    duplicates: int = 0
    unaccounted: int = 0
    excluded_kinds: list[str] = field(default_factory=list)


def completeness(ledger, classified, result) -> CompletenessReport:
    report = CompletenessReport(
        rows_read=ledger.accounting.rows_read,
        duplicates=ledger.accounting.duplicates_dropped,
    )
    unplaced = {
        e.fingerprint for e in result.exceptions
        if e.code in {"UNCLASSIFIED", "UNMATCHED_TRANSFER_OUT"}
    }
    excluded_kinds: set[str] = set()
    for tx in classified.transactions:
        if tx.fingerprint in unplaced:
            report.in_exceptions += 1
        elif tx.kind in EXCLUDED_KINDS:
            report.excluded_with_reason += 1
            excluded_kinds.add(tx.kind.value)
        else:
            report.processed += 1
    report.excluded_kinds = sorted(excluded_kinds)
    # An unrecognised file is a venue nobody loaded - the failure this gate
    # exists to catch.  Its rows count as read so the identity genuinely breaks.
    report.rows_read += ledger.accounting.unrecognised_rows
    report.unaccounted = report.rows_read - (
        report.processed + report.excluded_with_reason
        + report.in_exceptions + report.duplicates
    )
    return report


def _write_csv(path: Path, columns: list[str], rows) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


def _describe_lots(disposal) -> str:
    """Render the lots behind a disposal using the cost recorded when they were
    taken.  Recomputing it here would disagree with the disposal's own cost
    whenever a lot has since had transit units written off it."""
    return "; ".join(
        f"{qty} acquired {lot.acquired_utc.date()} at EUR {to_cents(lot_cost)}"
        f"{' (asserted)' if lot.asserted else ''}"
        for lot, qty, lot_cost in disposal.matched
    )


def _missing_value_note(result) -> list[str]:
    count = sum(1 for e in result.exceptions if e.code == "MISSING_VALUE")
    if not count:
        return []
    return [
        f"WARNING: {count} rows have no stated euro value in the source export.",
        "Revolut does not price staking and learn rewards in its crypto statement,",
        "so income and the cost basis of those coins understate reality. Supply",
        "values via review.csv, or accept that income is understated and the gain",
        "on those coins is overstated when they are sold.",
        "",
    ]


def _methodology(summary, result, ledger, classified, report, policy) -> str:
    """A statement of how the figures were derived, for the file.

    Six years from now the CSVs alone prove nothing: a number with no account
    of the rules applied, the documents read and the judgements made is weak
    evidence. This is the covering note that makes the rest defensible.
    """
    acc = ledger.accounting
    lines = [
        f"HOW THE TAX YEAR {summary.year} FIGURES WERE DERIVED",
        "=" * 64, "",
        "1. THE CHARGE",
        "   Article 20E of the Income Tax Law, inserted by the Income Tax",
        "   (Amending) (No. 4) Law of 2025, published in the Official Gazette on",
        "   31 December 2025 and applying to disposals from 1 January 2026.",
        "   A flat 8% on net profit from crypto-asset disposals. Not capital",
        "   gains tax; not aggregated with other income.", "",
        "2. WHAT WAS TREATED AS A DISPOSAL",
        "   Sale for fiat, crypto-to-crypto exchange, payment for goods or",
        "   services, gift or donation. Transfers between the taxpayer's own",
        "   wallets are not disposals and were matched out.", "",
        "3. COST BASIS",
        "   FIFO, applied universally across all venues rather than per wallet.",
        "   FIFO is not in the statute; it is the Tax Department's stated",
        "   position in its FAQ on the regime, which is what applies on audit.",
        "   No rebasing at 1 January 2026: disposals are measured from original",
        "   acquisition cost whenever the assets were acquired.", "",
        "4. TAX YEAR AND CURRENCY",
        "   Calendar year, with the boundary taken in Nicosia local time, so a",
        "   disposal late on 31 December UTC falls in the following year.",
        "   All amounts in euro, taken from the venue's own stated value at the",
        "   time of each transaction. No third-party prices were used.", "",
        "5. LOSSES",
        "   Offset only crypto disposal gains of the same tax year. Not carried",
        "   forward or back, not set against other income. Unused losses expire.", "",
        "6. SOURCE DOCUMENTS",
    ]
    lines += [f"   {name}" for name in sorted(
        {tx.source_file for tx in classified.transactions})] or ["   (none)"]
    lines += [
        f"   Rows read {acc.rows_read}; processed {report.processed}; "
        f"excluded as non-events {report.excluded_with_reason}; "
        f"duplicates removed {acc.duplicates_dropped}; "
        f"unaccounted {report.unaccounted}.",
    ]
    if acc.excluded_files:
        lines.append("   Deliberately not read: " + ", ".join(acc.excluded_files))
    lines += ["", "7. TREATMENT POLICY APPLIED",
              "   The treatment of income-like receipts is not settled; Tax",
              "   Department guidance was outstanding when these figures were",
              "   produced. The choices applied were:"]
    if policy is not None:
        lines += [f"   {c:<10} {policy.treatment(c).value}" for c in sorted(policy.treatments)]
    lines += ["   sensitivity.csv shows the figures under every alternative.", ""]
    lines += ["8. EXCLUDED FROM THE 8% POT",
              "   Mining: outside Article 20E entirely; taxed under the general",
              "   rules. Mining-origin lots are tracked separately and a disposal",
              "   spanning mined and purchased lots is split at the lot boundary.",
              "   eToro: out of scope. Those positions were sold for cash in",
              "   2024-25, before Article 20E, so nothing carries into the lots",
              "   disposed of here. Positions still held there are unrealised.",
              "   Assets lost rather than disposed of are removed from holdings",
              "   and netted nowhere; a theft is not a disposal.", ""]
    if classified.needs_review:
        lines.append(f"9. ROWS SETTLED BY HUMAN JUDGEMENT: {len(classified.needs_review)}")
        lines.append("   Recorded individually in review.csv with the decision taken.")
        lines.append("")
    lines += [
        "RETENTION",
        "   Keep this file, the CSV schedules beside it and the source",
        "   statements named above for six years from the end of the tax year,",
        "   being the limitation period.", "",
        "This is a record of computation, not tax advice.", "",
    ]
    return "\n".join(lines)


def write_all(outdir, summary, result, ledger, classified, sensitivity_rows,
              report: CompletenessReport, final: bool = False, policy=None) -> None:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    year = summary.year

    _write_csv(
        outdir / f"disposals_{year}.csv",
        ["timestamp_utc", "asset", "quantity", "eur_proceeds", "eur_fee",
         "eur_cost", "gain", "in_scope", "matched_lots", "fingerprint"],
        [[d.timestamp_utc.isoformat(), d.asset, d.quantity, to_cents(d.eur_proceeds),
          to_cents(d.eur_fee), to_cents(d.eur_cost), to_cents(d.gain), d.in_scope,
          _describe_lots(d), d.fingerprint]
         for d in result.disposals if _tax_year(d.timestamp_utc) == year],
    )

    _write_csv(
        outdir / f"income_{year}.csv",
        ["timestamp_utc", "category", "asset", "quantity", "eur_value",
         "fingerprint"],
        [[i.timestamp_utc.isoformat(), i.category, i.asset, i.quantity,
          to_cents(i.eur_value), i.fingerprint]
         for i in result.income if _tax_year(i.timestamp_utc) == year],
    )

    _write_csv(
        outdir / f"holdings_{year}.csv",
        ["asset", "quantity", "eur_cost", "acquired_utc", "asserted"],
        [[asset, lot.quantity, to_cents(lot.eur_cost),
          lot.acquired_utc.isoformat(), lot.asserted]
         for asset, lots in sorted(result.open_lots.items()) for lot in lots],
    )

    _write_csv(
        outdir / "lost_assets.csv",
        ["date", "asset", "quantity", "eur_cost", "reason"],
        [[l.when.date().isoformat(), l.asset, l.quantity, to_cents(l.eur_cost),
          l.reason] for l in result.lost],
    )

    _write_csv(
        outdir / "exceptions.csv",
        ["code", "fingerprint", "detail"],
        [[e.code, e.fingerprint, e.detail] for e in result.exceptions],
    )

    _write_csv(
        outdir / "sensitivity.csv",
        ["policy_combination", "net_gain", "tax_due", "total_income"],
        [["; ".join(f"{k}={v.value}" for k, v in sorted(r.policy_combination.items())),
          to_cents(r.net_gain), to_cents(r.tax_due), to_cents(r.total_income)]
         for r in sensitivity_rows],
    )

    write_review(outdir / "review.csv", classified.needs_review)
    write_dashboard(outdir / "dashboard.html", summary, result, classified)
    (outdir / "methodology.txt").write_text(
        _methodology(summary, result, ledger, classified, report, policy),
        encoding="utf-8")

    (outdir / "completeness.txt").write_text(
        "\n".join([
            f"Rows read from statements : {report.rows_read}",
            f"  processed               : {report.processed}",
            f"  excluded with reason    : {report.excluded_with_reason} "
            f"({', '.join(report.excluded_kinds) or 'none'})",
            f"  in exceptions           : {report.in_exceptions}",
            f"  duplicates dropped      : {report.duplicates}",
            f"  UNACCOUNTED             : {report.unaccounted}",
            "",
            f"Files read      : {ledger.accounting.files_read}",
            f"Empty files     : {', '.join(ledger.accounting.empty_files) or 'none'}",
            f"Unrecognised    : {', '.join(ledger.accounting.unrecognised_files) or 'none'}",
            f"Excluded by design: {', '.join(ledger.accounting.excluded_files) or 'none'}",
            "",
        ]),
        encoding="utf-8",
    )

    stamp = "" if final and not summary.provisional else "*** PROVISIONAL ***\n\n"
    income_lines = [f"  {cat:<12} EUR {to_cents(value)}"
                    for cat, value in sorted(summary.income_by_category.items())]
    (outdir / "article20e_summary.txt").write_text(
        stamp
        + "\n".join([
            f"Cyprus Article 20E summary - tax year {year}",
            "",
            f"Disposal proceeds        EUR {to_cents(summary.proceeds)}",
            f"Acquisition cost         EUR {to_cents(summary.cost)}",
            f"Net gain (ring-fenced)   EUR {to_cents(summary.net_gain)}",
            f"Tax due at 8%            EUR {summary.tax_due}",
            "",
            "Ordinary income (taxed separately, not at 8%):",
            *(income_lines or ["  none"]),
            "",
            f"Excluded - mining, outside 20E   EUR {to_cents(summary.excluded_mining)}",
            f"Lost, not disposed of            EUR {to_cents(summary.lost_cost)}",
            "  Recorded so holdings stay accurate. NOT deductible: a theft is not",
            "  a disposal, so Article 20E gives no relief, and claiming a loss",
            "  against other income needs a trade or business.",
            "",
            *_missing_value_note(result),
            f"Disposals with no cost basis     {summary.missing_basis_count}"
            f" ({summary.missing_basis_share:.1%} of gross gain)",
            "",
            "Losses offset only crypto disposal gains of the same year. Unused",
            "losses expire; nothing carries forward.",
            "",
            ETORO_STANDING_NOTE,
            "",
        ]),
        encoding="utf-8",
    )
