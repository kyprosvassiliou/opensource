"""Regression tests for the whole-branch review findings."""
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from cytax.classify import Decision, classify
from cytax.fifo import run_fifo
from cytax.ingest import Ledger, RowAccounting, load_statements
from cytax.models import Kind, Lot, Tx
from cytax.money import to_decimal
from cytax.policy import Policy, Treatment
from cytax.reports import completeness, write_all
from cytax.tax import aggregate
from cytax.transfers import match_transfers

UTC = timezone.utc
POLICY = Policy.load(Path("policy.toml"))
REVOLUT_HEADER = "Symbol,Type,Quantity,Price,Value,Fees,Date"


def tx(kind, asset, qty, eur, at, fp, counter=None, counter_qty=None, fee="0", desc=""):
    when = datetime.fromisoformat(at)
    return Tx(timestamp_utc=when, venue="revolut", kind=kind, asset=asset,
              quantity=Decimal(qty), counter_asset=counter,
              counter_quantity=None if counter_qty is None else Decimal(counter_qty),
              eur_value=None if eur is None else Decimal(eur), eur_fee=Decimal(fee),
              source_file="f.csv", source_row=2, raw_description=desc or kind.value,
              external_id=None, fingerprint=fp.ljust(64, "x"))


# --- Critical 1: summary and schedule must use the same tax year -------------

def test_schedule_and_summary_agree_on_the_tax_year(tmp_path):
    """A disposal at 23:00 UTC on 31 Dec is next year in Nicosia (UTC+2)."""
    buy = tx(Kind.BUY, "BTC", "1", "1000", "2026-01-01T10:00:00+00:00", "b1")
    late = tx(Kind.SELL, "BTC", "1", "1800", "2026-12-31T23:00:00+00:00", "s1")
    result = run_fifo([buy, late])
    summary = aggregate(result, 2026)
    classified = classify(Ledger([buy, late], RowAccounting()), POLICY, {})
    outdir = tmp_path / "out"
    write_all(outdir, summary, result, Ledger([buy, late], RowAccounting()),
              classified, [], completeness(Ledger([buy, late], RowAccounting()),
                                           classified, result))
    rows = (outdir / "disposals_2026.csv").read_text().strip().splitlines()[1:]
    assert summary.net_gain == Decimal("0"), "Nicosia pushes this into 2027"
    assert rows == [], "schedule must not contain a row the summary excluded"


# --- Critical 2: an unpriced disposal must not manufacture a loss ------------

def test_unpriced_disposal_does_not_manufacture_a_loss():
    good = tx(Kind.SELL, "BTC", "1", "3000", "2026-06-01T10:00:00+00:00", "s1")
    bad = tx(Kind.SELL, "ETH", "1", None, "2026-07-01T10:00:00+00:00", "s2")
    lots = [Lot(datetime(2025, 1, 1, tzinfo=UTC), "BTC", Decimal("1"),
                Decimal("1000"), "o1"),
            Lot(datetime(2025, 1, 1, tzinfo=UTC), "ETH", Decimal("1"),
                Decimal("5000"), "o2")]
    summary = aggregate(run_fifo([good, bad], opening_balances=lots), 2026)
    assert summary.net_gain == Decimal("2000")
    assert summary.tax_due == Decimal("160.00")


def test_unpriced_disposal_forces_the_provisional_stamp():
    bad = tx(Kind.SELL, "ETH", "1", None, "2026-07-01T10:00:00+00:00", "s2")
    lot = Lot(datetime(2025, 1, 1, tzinfo=UTC), "ETH", Decimal("1"),
              Decimal("5000"), "o2")
    assert aggregate(run_fifo([bad], opening_balances=[lot]), 2026).provisional


# --- Critical 3: a mixed mining/bought disposal must split -------------------

def test_mixed_mining_and_bought_disposal_splits_at_the_lot_boundary():
    mined = tx(Kind.MINING, "BTC", "1", "500", "2026-01-01T10:00:00+00:00", "m1")
    bought = tx(Kind.BUY, "BTC", "9", "4500", "2026-02-01T10:00:00+00:00", "b1")
    sold = tx(Kind.SELL, "BTC", "10", "9000", "2026-06-01T10:00:00+00:00", "s1")
    summary = aggregate(run_fifo([mined, bought, sold]), 2026)
    assert summary.net_gain == Decimal("3600")
    assert summary.excluded_mining == Decimal("400")
    assert summary.tax_due == Decimal("288.00")


# --- Critical 4: the completeness gate must fail on an unloaded venue -------

def test_unrecognised_statement_file_breaks_the_completeness_gate(tmp_path):
    (tmp_path / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2026, 10:00:00 AM"\n')
    (tmp_path / "kraken_ledgers.csv").write_text("txid,refid,time,type\n1,2,3,trade\n")
    ledger = load_statements(tmp_path)
    classified = classify(ledger, POLICY, {})
    result = run_fifo(classified.transactions)
    assert ledger.accounting.unrecognised_files == ["kraken_ledgers.csv"]
    assert completeness(ledger, classified, result).unaccounted != 0


def test_cli_exits_two_when_a_venue_is_unloaded(tmp_path):
    from cytax.cli import main
    statements = tmp_path / "statements"
    statements.mkdir()
    (statements / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2026, 10:00:00 AM"\n')
    (statements / "kraken_ledgers.csv").write_text("txid,refid,time\n1,2,3\n")
    assert main(["--statements", str(statements), "--year", "2026",
                 "--outdir", str(tmp_path / "out"), "--policy", "policy.toml"]) == 2


# --- Important 5: a reversal row is not a fresh receipt ---------------------

def test_negative_amount_cashback_is_not_booked_as_a_second_receipt(tmp_path):
    from cytax.parsers.cryptocom_app import parse
    path = tmp_path / "c.csv"
    path.write_text(
        "Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
        "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
        "Transaction Kind,Transaction Hash\n"
        "2026-01-01 10:00:00,Card Cashback,CRO,10.0,,,EUR,2.50,2.9,"
        "referral_card_cashback,\n"
        "2026-01-02 10:00:00,Card Cashback Reversal,CRO,-10.0,,,EUR,2.50,2.9,"
        "card_cashback_reverted,\n")
    kinds = [t.kind for t in parse(path)]
    assert kinds[0] is Kind.CASHBACK
    assert kinds[1] is not Kind.CASHBACK, "a clawback is not another cashback"


# --- Important 6: dedupe must prefer the priced copy ------------------------

def test_dedupe_prefers_the_copy_that_carries_a_value(tmp_path):
    row_priced = 'BTC,Sell,1.0000,€550.00,€550.00,€0.00,"Jun 5, 2026, 2:15:00 PM"'
    row_blank = 'BTC,Sell,1.0000,,,,"Jun 5, 2026, 2:15:00 PM"'
    (tmp_path / "a_partial.csv").write_text(REVOLUT_HEADER + "\n" + row_blank + "\n")
    (tmp_path / "z_complete.csv").write_text(REVOLUT_HEADER + "\n" + row_priced + "\n")
    kept = load_statements(tmp_path).transactions
    assert len(kept) == 1
    assert kept[0].eur_value == Decimal("550.00")


# --- Important 7: the schedule's lot column must reconcile ------------------

def test_matched_lot_column_reconciles_with_the_disposal_cost(tmp_path):
    buy = tx(Kind.BUY, "XRP", "10", "500", "2026-01-01T10:00:00+00:00", "b1")
    out = tx(Kind.TRANSFER_OUT, "XRP", "10", "500", "2026-02-01T10:00:00+00:00", "t1")
    back = tx(Kind.TRANSFER_IN, "XRP", "9.8", "500", "2026-03-01T10:00:00+00:00", "t2")
    sell = tx(Kind.SELL, "XRP", "9.8", "900", "2026-06-01T10:00:00+00:00", "s1")
    txs = [buy, out, back, sell]
    result = run_fifo(txs, transfers=match_transfers(txs))
    summary = aggregate(result, 2026)
    ledger = Ledger(txs, RowAccounting())
    classified = classify(ledger, POLICY, {})
    outdir = tmp_path / "out"
    write_all(outdir, summary, result, ledger, classified, [],
              completeness(ledger, classified, result))
    import csv as _csv
    row = list(_csv.DictReader((outdir / "disposals_2026.csv").open()))[0]
    stated = Decimal(row["eur_cost"])
    from_column = sum(Decimal(part.split("EUR ")[1])
                      for part in row["matched_lots"].split("; "))
    assert from_column == stated


# --- Important 8: decimal-comma amounts must not be misread -----------------

def test_decimal_comma_is_not_read_as_a_thousands_separator():
    assert to_decimal("1,5") == Decimal("1.5")
    assert to_decimal("-0,75") == Decimal("-0.75")


def test_thousands_separators_still_parse():
    assert to_decimal("1,234.56") == Decimal("1234.56")
    assert to_decimal("1.234,56") == Decimal("1234.56")


# --- Important 11: transfer window must be configurable ---------------------

def test_cli_accepts_a_transfer_window(tmp_path):
    from cytax.cli import build_parser
    args = build_parser().parse_args(
        ["--statements", "s", "--year", "2026", "--outdir", "o",
         "--transfer-window-days", "400", "--transfer-tolerance", "0.2"])
    assert args.transfer_window_days == 400
    assert args.transfer_tolerance == Decimal("0.2")


# --- deliberate exclusions must not look like an unloaded venue ------------

def test_etoro_and_pdf_are_excluded_by_design_not_unrecognised(tmp_path):
    """Out-of-scope formats are recorded, but they are not a missing venue."""
    (tmp_path / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2026, 10:00:00 AM"\n')
    (tmp_path / "etoro-account-statement-2026.xlsx").write_bytes(b"PK\x03\x04stub")
    (tmp_path / "Revolut-dec-2026.pdf").write_bytes(b"%PDF-1.4 stub")
    ledger = load_statements(tmp_path)
    assert ledger.accounting.unrecognised_files == []
    assert sorted(ledger.accounting.excluded_files) == [
        "Revolut-dec-2026.pdf", "etoro-account-statement-2026.xlsx"]


def test_a_deliberate_exclusion_does_not_fail_the_gate(tmp_path):
    from cytax.cli import main
    statements = tmp_path / "statements"
    statements.mkdir()
    (statements / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2026, 10:00:00 AM"\n')
    (statements / "etoro.xlsx").write_bytes(b"PK\x03\x04stub")
    assert main(["--statements", str(statements), "--year", "2026",
                 "--outdir", str(tmp_path / "out"), "--policy", "policy.toml"]) == 0


def test_an_unknown_csv_still_fails_the_gate(tmp_path):
    """Excluding known formats must not weaken the real gate."""
    (tmp_path / "kraken_ledgers.csv").write_text("txid,refid,time\n1,2,3\n")
    ledger = load_statements(tmp_path)
    assert ledger.accounting.unrecognised_files == ["kraken_ledgers.csv"]


# --- Article 20E does not exist before 2026 --------------------------------

def test_a_year_before_2026_is_refused(tmp_path):
    """The engine must not produce a 'tax due' for a year the law predates."""
    from cytax.cli import main
    statements = tmp_path / "statements"
    statements.mkdir()
    (statements / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2025, 10:00:00 AM"\n'
        'BTC,Sell,1.0000,€2000.00,€2000.00,€0.00,"Jun 5, 2025, 10:00:00 AM"\n')
    assert main(["--statements", str(statements), "--year", "2025",
                 "--outdir", str(tmp_path / "out"), "--policy", "policy.toml"]) == 1
    assert not (tmp_path / "out" / "article20e_summary.txt").exists()


def test_the_first_article_20e_year_is_accepted(tmp_path):
    from cytax.cli import main
    statements = tmp_path / "statements"
    statements.mkdir()
    (statements / "revolut.csv").write_text(
        REVOLUT_HEADER + "\n"
        'BTC,Buy,1.0000,€1000.00,€1000.00,€0.00,"Jan 5, 2026, 10:00:00 AM"\n')
    assert main(["--statements", str(statements), "--year", "2026",
                 "--outdir", str(tmp_path / "out"), "--policy", "policy.toml"]) == 0
