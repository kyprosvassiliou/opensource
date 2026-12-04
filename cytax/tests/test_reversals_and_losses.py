from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.classify import Decision
from cytax.fifo import run_fifo
from cytax.lost import read_lost_assets
from cytax.models import Kind, Lot, Tx
from cytax.policy import Treatment
from cytax.tax import aggregate

UTC = timezone.utc


def tx(kind, asset, qty, eur, at, fp, desc=""):
    return Tx(timestamp_utc=datetime.fromisoformat(at), venue="cryptocom", kind=kind,
              asset=asset, quantity=Decimal(qty), counter_asset=None,
              counter_quantity=None,
              eur_value=None if eur is None else Decimal(eur), eur_fee=Decimal("0"),
              source_file="c.csv", source_row=2, raw_description=desc or kind.value,
              external_id=None, fingerprint=fp.ljust(64, "x"))


def cashback(qty, eur, at, fp):
    return tx(Kind.CASHBACK, "CRO", qty, eur, at, fp, "Card Cashback")


def reversal(qty, eur, at, fp):
    return tx(Kind.REVERSAL, "CRO", qty, eur, at, fp, "Card Cashback Reversal")


INCOME = {"cashback": Decision("cashback", Treatment.INCOME_AT_MARKET, True, False)}


def decisions(*txs):
    return {t.fingerprint: INCOME["cashback"] for t in txs}


# --- reversals --------------------------------------------------------------

def test_a_reversal_removes_the_coins_again():
    a = cashback("10", "2.50", "2026-01-01T10:00:00+00:00", "a")
    b = reversal("10", "2.50", "2026-01-02T10:00:00+00:00", "b")
    r = run_fifo([a, b], decisions=decisions(a, b))
    assert r.open_lots.get("CRO", []) == []


def test_a_reversal_claws_back_the_income():
    a = cashback("10", "2.50", "2026-01-01T10:00:00+00:00", "a")
    b = reversal("10", "2.50", "2026-01-02T10:00:00+00:00", "b")
    s = aggregate(run_fifo([a, b], decisions=decisions(a, b)), 2026)
    assert s.income_by_category.get("cashback", Decimal("0")) == Decimal("0")


def test_a_reversal_books_no_disposal_and_no_gain():
    a = cashback("10", "2.50", "2026-01-01T10:00:00+00:00", "a")
    b = reversal("10", "2.50", "2026-01-02T10:00:00+00:00", "b")
    r = run_fifo([a, b], decisions=decisions(a, b))
    assert r.disposals == []


def test_a_reversal_with_nothing_to_claw_back_is_flagged():
    b = reversal("10", "2.50", "2026-01-02T10:00:00+00:00", "b")
    r = run_fifo([b], decisions=decisions(b))
    assert any(e.code == "REVERSAL_WITHOUT_LOT" for e in r.exceptions)


def test_negative_amount_cashback_parses_as_a_reversal(tmp_path):
    from cytax.parsers.cryptocom_app import parse
    path = tmp_path / "c.csv"
    path.write_text(
        "Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
        "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
        "Transaction Kind,Transaction Hash\n"
        "2026-01-02 10:00:00,Card Cashback Reversal,CRO,-10.0,,,EUR,2.50,2.9,"
        "card_cashback_reverted,\n")
    assert parse(path)[0].kind is Kind.REVERSAL


# --- lost assets ------------------------------------------------------------

def test_lost_assets_file_is_read(tmp_path):
    path = tmp_path / "lost.csv"
    path.write_text("date,asset,quantity,reason\n"
                    "2024-03-29,MOBILE,65000,wallet hack\n")
    lost = read_lost_assets(path)
    assert len(lost) == 1
    assert lost[0].asset == "MOBILE" and lost[0].quantity == Decimal("65000")


def test_a_lost_lot_leaves_the_holdings():
    from cytax.lost import LostAsset
    buy = tx(Kind.BUY, "MOBILE", "65000", "317.05", "2024-03-01T10:00:00+00:00", "m")
    lost = [LostAsset(datetime(2024, 3, 29, tzinfo=UTC), "MOBILE",
                      Decimal("65000"), "wallet hack")]
    r = run_fifo([buy], lost_assets=lost)
    assert r.open_lots.get("MOBILE", []) == []


def test_a_loss_is_not_a_disposal_and_adds_no_gain():
    from cytax.lost import LostAsset
    buy = tx(Kind.BUY, "MOBILE", "65000", "317.05", "2024-03-01T10:00:00+00:00", "m")
    lost = [LostAsset(datetime(2024, 3, 29, tzinfo=UTC), "MOBILE",
                      Decimal("65000"), "wallet hack")]
    r = run_fifo([buy], lost_assets=lost)
    assert r.disposals == []
    assert sum(l.eur_cost for l in r.lost) == Decimal("317.05")


def test_losing_more_than_is_held_is_flagged():
    from cytax.lost import LostAsset
    buy = tx(Kind.BUY, "MOBILE", "100", "1.00", "2024-03-01T10:00:00+00:00", "m")
    lost = [LostAsset(datetime(2024, 3, 29, tzinfo=UTC), "MOBILE",
                      Decimal("65000"), "wallet hack")]
    r = run_fifo([buy], lost_assets=lost)
    assert any(e.code == "LOST_WITHOUT_LOT" for e in r.exceptions)


def test_lost_cost_is_reported_but_not_deducted_from_the_8_percent_pot():
    from cytax.lost import LostAsset
    buy = tx(Kind.BUY, "MOBILE", "65000", "317.05", "2024-03-01T10:00:00+00:00", "m")
    sold = tx(Kind.SELL, "BTC", "1", "1000", "2026-06-01T10:00:00+00:00", "s")
    lot = Lot(datetime(2025, 1, 1, tzinfo=UTC), "BTC", Decimal("1"),
              Decimal("400"), "o")
    lost = [LostAsset(datetime(2026, 3, 29, tzinfo=UTC), "MOBILE",
                      Decimal("65000"), "wallet hack")]
    s = aggregate(run_fifo([buy, sold], opening_balances=[lot], lost_assets=lost), 2026)
    assert s.net_gain == Decimal("600")
    assert s.lost_cost == Decimal("317.05")


def test_the_summary_does_not_imply_a_loss_is_claimable(tmp_path):
    """A salaried employee has no vehicle to deduct a theft loss."""
    import shutil
    from cytax.classify import classify as _classify
    from cytax.ingest import load_statements
    from cytax.lost import LostAsset
    from cytax.policy import Policy as _Policy
    from cytax.reports import completeness, write_all

    statements = tmp_path / "s"; statements.mkdir()
    shutil.copy(Path("tests/fixtures/revolut_clean_year.csv"), statements / "r.csv")
    ledger = load_statements(statements)
    c = _classify(ledger, _Policy.load(Path("policy.toml")), {})
    lost = [LostAsset(datetime(2026, 3, 1, tzinfo=UTC), "BTC",
                      Decimal("0.001"), "wallet hack")]
    r = run_fifo(c.transactions, decisions=c.decision, lost_assets=lost)
    s = aggregate(r, 2026)
    out = tmp_path / "out"
    write_all(out, s, r, ledger, c, [], completeness(ledger, c, r))
    text = (out / "article20e_summary.txt").read_text().lower()
    assert "not deductible" in text
    assert "ask your adviser" not in text
