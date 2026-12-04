import csv
import shutil
from pathlib import Path

from cytax.classify import classify
from cytax.cli import main
from cytax.fifo import run_fifo
from cytax.ingest import load_statements
from cytax.policy import Policy
from cytax.reports import completeness, write_all
from cytax.sensitivity import sensitivity
from cytax.tax import aggregate
from cytax.transfers import match_transfers

POLICY = Policy.load(Path("policy.toml"))
REVOLUT_FIX = Path("tests/fixtures/revolut_crypto_sample.csv")
CDC_FIX = Path("tests/fixtures/cryptocom_sample.csv")


def build(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(REVOLUT_FIX, statements / "revolut.csv")
    shutil.copy(CDC_FIX, statements / "cdc.csv")
    outdir = tmp_path / "out"
    ledger = load_statements(statements)
    classified = classify(ledger, POLICY, {})
    transfers = match_transfers(classified.transactions)
    result = run_fifo(classified.transactions, transfers=transfers,
                      decisions=classified.decision)
    summary = aggregate(result, 2026)
    rows = sensitivity(classified, 2026, ["cashback"], policy=POLICY,
                       transfers=transfers)
    write_all(outdir, summary, result, ledger, classified, rows,
              completeness(ledger, classified, result))
    return outdir, summary


def read_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_every_expected_file_is_written(tmp_path):
    outdir, _ = build(tmp_path)
    for name in ["article20e_summary.txt", "disposals_2026.csv", "income_2026.csv",
                 "holdings_2026.csv", "exceptions.csv", "sensitivity.csv",
                 "review.csv", "completeness.txt"]:
        assert (outdir / name).exists(), name


def test_disposal_schedule_names_every_matched_lot(tmp_path):
    outdir, _ = build(tmp_path)
    rows = read_rows(outdir / "disposals_2026.csv")
    assert rows
    assert all("matched_lots" in r for r in rows)
    assert any(r["matched_lots"] for r in rows)


def test_disposal_rows_carry_acquisition_dates_and_costs(tmp_path):
    outdir, _ = build(tmp_path)
    row = read_rows(outdir / "disposals_2026.csv")[0]
    for column in ["timestamp_utc", "asset", "quantity", "eur_proceeds",
                   "eur_cost", "gain", "matched_lots"]:
        assert column in row


def test_provisional_stamp_present_unless_final(tmp_path):
    outdir, _ = build(tmp_path)
    assert "PROVISIONAL" in (outdir / "article20e_summary.txt").read_text()


def test_summary_carries_the_etoro_standing_note(tmp_path):
    outdir, _ = build(tmp_path)
    assert "eToro" in (outdir / "article20e_summary.txt").read_text()


def test_summary_reports_the_tax_due(tmp_path):
    outdir, summary = build(tmp_path)
    assert str(summary.tax_due) in (outdir / "article20e_summary.txt").read_text()


def test_income_report_separates_interest_from_other_categories(tmp_path):
    outdir, _ = build(tmp_path)
    categories = {r["category"] for r in read_rows(outdir / "income_2026.csv")}
    assert "interest" in categories


def test_cli_writes_reports_and_exits_zero(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(REVOLUT_FIX, statements / "revolut.csv")
    outdir = tmp_path / "out"
    code = main(["--statements", str(statements), "--year", "2026",
                 "--outdir", str(outdir), "--policy", "policy.toml"])
    assert code == 0
    assert (outdir / "article20e_summary.txt").exists()


def test_cli_exits_two_when_rows_are_unaccounted_for(tmp_path, monkeypatch):
    import cytax.cli as cli

    class Broken:
        rows_read = 10
        processed = 1
        excluded_with_reason = 0
        in_exceptions = 0
        duplicates = 0
        unaccounted = 9
        excluded_kinds = []

    monkeypatch.setattr(cli, "completeness", lambda *a, **k: Broken())
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(REVOLUT_FIX, statements / "revolut.csv")
    assert main(["--statements", str(statements), "--year", "2026",
                 "--outdir", str(tmp_path / "out"), "--policy", "policy.toml"]) == 2


def test_final_flag_removes_the_provisional_stamp_on_a_clean_year(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(Path("tests/fixtures/revolut_clean_year.csv"), statements / "r.csv")
    outdir = tmp_path / "out"
    assert main(["--statements", str(statements), "--year", "2026", "--final",
                 "--outdir", str(outdir), "--policy", "policy.toml"]) == 0
    assert "PROVISIONAL" not in (outdir / "article20e_summary.txt").read_text()


def test_final_flag_cannot_override_a_missing_cost_basis(tmp_path):
    """--final says the year is complete; it does not say the data is sound."""
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(REVOLUT_FIX, statements / "revolut.csv")
    outdir = tmp_path / "out"
    main(["--statements", str(statements), "--year", "2026", "--final",
          "--outdir", str(outdir), "--policy", "policy.toml"])
    assert "PROVISIONAL" in (outdir / "article20e_summary.txt").read_text()


def test_clean_year_gain_is_computed_from_the_matched_lot(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(Path("tests/fixtures/revolut_clean_year.csv"), statements / "r.csv")
    outdir = tmp_path / "out"
    main(["--statements", str(statements), "--year", "2026",
          "--outdir", str(outdir), "--policy", "policy.toml"])
    text = (outdir / "article20e_summary.txt").read_text()
    # sold 0.01 BTC for 600 less 1 fee, basis half of 1000
    assert "EUR 99" in text


def test_summary_amounts_are_rendered_to_two_decimals(tmp_path):
    """Full precision is kept through the engine and rounded only here."""
    import re
    outdir, _ = build(tmp_path)
    text = (outdir / "article20e_summary.txt").read_text()
    amounts = re.findall(r"EUR (-?\d+\.\d+)", text)
    assert amounts
    assert all(len(a.split(".")[1]) == 2 for a in amounts), amounts


def test_disposal_rows_are_rendered_to_two_decimals(tmp_path):
    outdir, _ = build(tmp_path)
    for row in read_rows(outdir / "disposals_2026.csv"):
        for column in ["eur_proceeds", "eur_cost", "gain"]:
            assert len(row[column].split(".")[1]) == 2, row


def test_summary_warns_when_rows_have_no_stated_euro_value(tmp_path):
    """Revolut does not price staking rewards, so income is understated."""
    from cytax.models import ExceptionRow

    outdir = tmp_path / "out"
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(REVOLUT_FIX, statements / "r.csv")
    ledger = load_statements(statements)
    classified = classify(ledger, POLICY, {})
    result = run_fifo(classified.transactions, decisions=classified.decision)
    result.exceptions.append(ExceptionRow("MISSING_VALUE", "x" * 64, "no value"))
    summary = aggregate(result, 2026)
    write_all(outdir, summary, result, ledger, classified, [],
              completeness(ledger, classified, result))
    text = (outdir / "article20e_summary.txt").read_text()
    assert "no stated euro value" in text
    assert "understate" in text


def test_a_run_writes_the_dashboard(tmp_path):
    outdir, _ = build(tmp_path)
    assert (outdir / "dashboard.html").exists()
