"""Load a statements directory into one canonical, deduplicated ledger.

Two deduplication problems arise from how exports are actually produced:

1. The same export saved twice under different names.  Identical rows produce
   identical fingerprints, so an exact-fingerprint pass removes them.

2. A full-history export alongside a year-scoped re-export of the same venue.
   Here the overlapping rows are the same events, but a run of genuinely
   identical rows (repeated identical cashbacks, say) is numbered from zero in
   each file, so their fingerprints differ.  Summing the files would invent
   transactions.  The rule is therefore: for each identity, keep the largest
   count any single file reports, never the sum.  A subset file can then never
   inflate the corpus, and a file that genuinely holds more of an identity
   than its neighbours still contributes them all.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .models import Tx
from .parsers import parser_for

READABLE_SUFFIXES = {".csv"}

#: Formats deliberately outside this engine's scope.  They are recorded so the
#: run is honest about what it ignored, but they are not an unloaded venue and
#: must not fire the completeness gate - that gate exists to catch a venue
#: nobody noticed was missing, which is a different failure.
EXCLUDED_SUFFIXES = {".pdf", ".xlsx", ".xls", ".txt", ".md", ".json", ".zip"}


@dataclass
class RowAccounting:
    files_read: int = 0
    rows_read: int = 0
    rows_parsed: int = 0
    duplicates_dropped: int = 0
    empty_files: list[str] = field(default_factory=list)
    unrecognised_files: list[str] = field(default_factory=list)
    unrecognised_rows: int = 0
    excluded_files: list[str] = field(default_factory=list)


@dataclass
class Ledger:
    transactions: list[Tx]
    accounting: RowAccounting


def _read_header(path: Path) -> list[str] | None:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        try:
            return next(csv.reader(handle))
        except StopIteration:
            return None


def _count_data_rows(path: Path) -> int:
    """Rows in a file no parser claimed, so the gate can see what was skipped."""
    try:
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
            return max(sum(1 for _ in handle) - 1, 0)
    except OSError:
        return 0


def _identity_of(tx: Tx) -> tuple:
    """The row's identity with the occurrence index removed."""
    return (
        tx.timestamp_utc,
        tx.venue,
        tx.kind,
        tx.asset,
        str(tx.quantity),
        tx.raw_description,
    )


def load_statements(directory: Path) -> Ledger:
    directory = Path(directory)
    accounting = RowAccounting()
    per_file: list[list[Tx]] = []

    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in EXCLUDED_SUFFIXES:
            accounting.excluded_files.append(path.name)
            continue
        if suffix not in READABLE_SUFFIXES:
            accounting.unrecognised_files.append(path.name)
            accounting.unrecognised_rows += _count_data_rows(path)
            continue
        header = _read_header(path)
        if header is None:
            accounting.files_read += 1
            accounting.empty_files.append(path.name)
            continue
        parser = parser_for(header)
        if parser is None:
            accounting.unrecognised_files.append(path.name)
            accounting.unrecognised_rows += _count_data_rows(path)
            continue
        accounting.files_read += 1
        rows = parser.parse(path)
        accounting.rows_read += len(rows)
        if not rows:
            accounting.empty_files.append(path.name)
            continue
        per_file.append(rows)

    # Keep, for each identity, the file that reports the most of it.
    best: dict[tuple, list[Tx]] = {}
    for rows in per_file:
        grouped: dict[tuple, list[Tx]] = {}
        for tx in rows:
            grouped.setdefault(_identity_of(tx), []).append(tx)
        for identity, group in grouped.items():
            current = best.get(identity)
            if current is None or len(group) > len(current):
                best[identity] = group
            elif len(group) == len(current):
                # Same count from two files: keep the copy that carries values.
                # A year-scoped re-export can omit the Value column entirely.
                priced = sum(1 for t in group if t.eur_value is not None)
                if priced > sum(1 for t in current if t.eur_value is not None):
                    best[identity] = group

    transactions = [tx for group in best.values() for tx in group]
    transactions.sort(key=lambda t: (t.timestamp_utc, t.venue, t.fingerprint))
    accounting.rows_parsed = len(transactions)
    accounting.duplicates_dropped = accounting.rows_read - accounting.rows_parsed
    return Ledger(transactions=transactions, accounting=accounting)
