import shutil
from pathlib import Path

from cytax.classify import classify
from cytax.fifo import run_fifo
from cytax.ingest import load_statements
from cytax.models import Kind
from cytax.policy import Policy
from cytax.reports import completeness
from cytax.transfers import match_transfers

POLICY = Policy.load(Path("policy.toml"))
REVOLUT_FIX = Path("tests/fixtures/revolut_crypto_sample.csv")
CDC_FIX = Path("tests/fixtures/cryptocom_sample.csv")


def pipeline(tmp_path):
    ledger = load_statements(tmp_path)
    classified = classify(ledger, POLICY, {})
    transfers = match_transfers(classified.transactions)
    result = run_fifo(classified.transactions, transfers=transfers,
                      decisions=classified.decision)
    return ledger, classified, result


def test_every_input_row_is_accounted_for(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "revolut.csv")
    shutil.copy(CDC_FIX, tmp_path / "cdc.csv")
    c = completeness(*pipeline(tmp_path))
    assert c.rows_read == (c.processed + c.excluded_with_reason
                           + c.in_exceptions + c.duplicates)
    assert c.unaccounted == 0


def test_duplicates_are_counted_in_the_reconciliation(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "a.csv")
    shutil.copy(REVOLUT_FIX, tmp_path / "b.csv")
    c = completeness(*pipeline(tmp_path))
    assert c.duplicates == 8
    assert c.unaccounted == 0


def test_non_events_are_excluded_with_a_reason_not_processed(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "revolut.csv")
    c = completeness(*pipeline(tmp_path))
    assert c.excluded_with_reason >= 1


def test_unclassified_rows_land_in_exceptions(tmp_path):
    (tmp_path / "cdc.csv").write_text(
        Path("tests/fixtures/cryptocom_novel_kind.csv").read_text())
    c = completeness(*pipeline(tmp_path))
    assert c.in_exceptions == 1
    assert c.unaccounted == 0


def test_report_lists_the_kinds_behind_each_bucket(tmp_path):
    shutil.copy(REVOLUT_FIX, tmp_path / "revolut.csv")
    c = completeness(*pipeline(tmp_path))
    assert Kind.NON_EVENT.value in c.excluded_kinds
