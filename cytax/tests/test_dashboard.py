import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.classify import classify
from cytax.dashboard import harvest_headroom, write_dashboard
from cytax.fifo import run_fifo
from cytax.ingest import load_statements
from cytax.policy import Policy
from cytax.tax import aggregate

POLICY = Policy.load(Path("policy.toml"))
FIX = Path("tests/fixtures/revolut_clean_year.csv")


def build(tmp_path):
    statements = tmp_path / "statements"
    statements.mkdir()
    shutil.copy(FIX, statements / "r.csv")
    ledger = load_statements(statements)
    classified = classify(ledger, POLICY, {})
    result = run_fifo(classified.transactions, decisions=classified.decision)
    summary = aggregate(result, 2026)
    out = tmp_path / "dashboard.html"
    write_dashboard(out, summary, result, classified)
    return out, summary


def test_headroom_equals_the_realised_gain_when_positive():
    assert harvest_headroom(Decimal("659.91")) == Decimal("659.91")


def test_headroom_is_zero_when_the_year_is_already_a_loss():
    """Cyprus losses expire; harvesting into a loss year achieves nothing."""
    assert harvest_headroom(Decimal("-500")) == Decimal("0")


def test_dashboard_is_one_self_contained_file(tmp_path):
    out, _ = build(tmp_path)
    html = out.read_text()
    assert html.startswith("<!DOCTYPE html>")
    assert "<script src=" not in html and "<link rel=\"stylesheet\"" not in html


def test_dashboard_states_the_tax_and_the_headroom(tmp_path):
    out, summary = build(tmp_path)
    html = out.read_text()
    assert str(summary.tax_due) in html
    assert "headroom" in html.lower()


def test_dashboard_warns_that_losses_do_not_carry_forward(tmp_path):
    out, _ = build(tmp_path)
    assert "carry forward" in out.read_text().lower()


def test_dashboard_lists_open_positions_with_cost(tmp_path):
    out, _ = build(tmp_path)
    assert "BTC" in out.read_text()


def test_dashboard_has_an_editable_price_field_per_asset(tmp_path):
    """Prices are typed in, so the page stays offline."""
    assert 'data-price-for="BTC"' in build(tmp_path)[0].read_text()
