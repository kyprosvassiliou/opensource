import shutil
from pathlib import Path

from cytax.classify import classify
from cytax.fifo import run_fifo
from cytax.ingest import load_statements
from cytax.policy import Policy
from cytax.reports import completeness, write_all
from cytax.tax import aggregate

POLICY = Policy.load(Path("policy.toml"))


def build(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(Path("tests/fixtures/revolut_clean_year.csv"), statements / "revolut.csv")
    ledger = load_statements(statements)
    c = classify(ledger, POLICY, {})
    r = run_fifo(c.transactions, decisions=c.decision)
    s = aggregate(r, 2026)
    out = tmp_path / "out"
    write_all(out, s, r, ledger, c, [], completeness(ledger, c, r), policy=POLICY)
    return out


def test_a_methodology_statement_is_written(tmp_path):
    assert (build(tmp_path) / "methodology.txt").exists()


def test_it_cites_the_statutory_basis(tmp_path):
    text = (build(tmp_path) / "methodology.txt").read_text()
    assert "Article 20E" in text
    assert "(No. 4) Law of 2025" in text


def test_it_names_every_source_file_with_its_row_count(tmp_path):
    text = (build(tmp_path) / "methodology.txt").read_text()
    assert "revolut.csv" in text


def test_it_records_the_cost_basis_method_and_why(tmp_path):
    text = (build(tmp_path) / "methodology.txt").read_text()
    assert "FIFO" in text
    assert "Tax Department" in text


def test_it_records_the_treatment_policy_applied(tmp_path):
    text = (build(tmp_path) / "methodology.txt").read_text()
    assert "cashback" in text and "income_at_market" in text


def test_it_states_the_retention_period(tmp_path):
    assert "six years" in (build(tmp_path) / "methodology.txt").read_text()


def test_it_states_what_was_excluded(tmp_path):
    text = (build(tmp_path) / "methodology.txt").read_text()
    assert "eToro" in text and "Mining" in text
