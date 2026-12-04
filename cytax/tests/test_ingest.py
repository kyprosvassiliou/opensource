import shutil
from pathlib import Path

import pytest

from cytax.ingest import load_statements

REVOLUT_FIX = Path("tests/fixtures/revolut_crypto_sample.csv")
CDC_FIX = Path("tests/fixtures/cryptocom_sample.csv")
REVOLUT_HEADER = "Symbol,Type,Quantity,Price,Value,Fees,Date"
UNIQUE_IN_REVOLUT_FIX = 8


def test_single_file_loads_every_row(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "a.csv")
    ledger = load_statements(tmp_path)
    assert len(ledger.transactions) == UNIQUE_IN_REVOLUT_FIX
    assert ledger.accounting.duplicates_dropped == 0


def test_byte_identical_duplicate_files_are_deduplicated(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "a.csv")
    shutil.copy(REVOLUT_FIX, tmp_path / "b.csv")
    ledger = load_statements(tmp_path)
    assert len(ledger.transactions) == UNIQUE_IN_REVOLUT_FIX
    assert ledger.accounting.duplicates_dropped == UNIQUE_IN_REVOLUT_FIX


def test_overlapping_date_ranges_collapse_overlap_and_keep_the_rest(tmp_path):
    full = REVOLUT_FIX.read_text().splitlines()
    (tmp_path / "full.csv").write_text("\n".join(full) + "\n")
    # a year-scoped re-export: the header plus only the 2026 rows
    subset = [full[0]] + [ln for ln in full[1:] if "2026" in ln]
    (tmp_path / "2026.csv").write_text("\n".join(subset) + "\n")
    ledger = load_statements(tmp_path)
    fps = [t.fingerprint for t in ledger.transactions]
    assert len(fps) == len(set(fps))
    assert len(ledger.transactions) == UNIQUE_IN_REVOLUT_FIX
    assert any(t.timestamp_utc.year == 2017 for t in ledger.transactions)
    assert any(t.timestamp_utc.year == 2026 for t in ledger.transactions)


def test_repeated_identical_rows_survive_within_one_file(tmp_path):
    header = REVOLUT_HEADER
    row = 'CRO,Buy,1.0000,€0.10,€0.10,€0.00,"Feb 2, 2026, 9:00:00 AM"'
    (tmp_path / "a.csv").write_text("\n".join([header, row, row, row]) + "\n")
    assert len(load_statements(tmp_path).transactions) == 3


def test_subset_export_of_repeated_rows_does_not_inflate_the_count(tmp_path):
    header = REVOLUT_HEADER
    row = 'CRO,Buy,1.0000,€0.10,€0.10,€0.00,"Feb 2, 2026, 9:00:00 AM"'
    (tmp_path / "full.csv").write_text("\n".join([header, row, row, row]) + "\n")
    (tmp_path / "subset.csv").write_text("\n".join([header, row, row]) + "\n")
    ledger = load_statements(tmp_path)
    assert len(ledger.transactions) == 3
    assert ledger.accounting.duplicates_dropped == 2


def test_header_only_file_is_recorded_as_empty_not_an_error(tmp_path):
    (tmp_path / "empty.csv").write_text(REVOLUT_HEADER + "\n")
    ledger = load_statements(tmp_path)
    assert ledger.accounting.empty_files == ["empty.csv"]
    assert ledger.transactions == []


def test_zero_byte_file_is_recorded_as_empty_not_unrecognised(tmp_path):
    (tmp_path / "nothing.csv").write_text("")
    assert load_statements(tmp_path).accounting.empty_files == ["nothing.csv"]


def test_unrecognised_csv_is_listed_not_silently_skipped(tmp_path):
    (tmp_path / "kraken_ledgers.csv").write_text("txid,refid,time\n1,2,3\n")
    a = load_statements(tmp_path).accounting
    assert a.unrecognised_files == ["kraken_ledgers.csv"]


def test_a_notes_file_is_excluded_by_design_not_unrecognised(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    a = load_statements(tmp_path).accounting
    assert a.excluded_files == ["notes.txt"] and a.unrecognised_files == []


def test_two_venues_load_together(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "revolut.csv")
    shutil.copy(CDC_FIX, tmp_path / "cdc.csv")
    venues = {t.venue for t in load_statements(tmp_path).transactions}
    assert venues == {"revolut", "cryptocom"}


def test_rows_read_equals_rows_parsed_plus_duplicates(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "a.csv")
    shutil.copy(REVOLUT_FIX, tmp_path / "b.csv")
    shutil.copy(CDC_FIX, tmp_path / "cdc.csv")
    a = load_statements(tmp_path).accounting
    assert a.rows_read == a.rows_parsed + a.duplicates_dropped
    assert a.files_read == 3


def test_transactions_are_ordered_by_timestamp(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "a.csv")
    shutil.copy(CDC_FIX, tmp_path / "cdc.csv")
    stamps = [t.timestamp_utc for t in load_statements(tmp_path).transactions]
    assert stamps == sorted(stamps)
