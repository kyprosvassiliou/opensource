from datetime import datetime, timezone
from decimal import Decimal

from cytax.classify import Decision
from cytax.fifo import run_fifo
from cytax.models import Kind, Lot, Tx
from cytax.policy import Treatment
from cytax.transfers import match_transfers

UTC = timezone.utc


def tx(kind, asset, qty, eur, at="2026-01-01", venue="revolut", counter=None,
       counter_qty=None, fee="0", desc=""):
    y, m, d = (int(p) for p in at.split("-"))
    return Tx(timestamp_utc=datetime(y, m, d, tzinfo=UTC), venue=venue, kind=kind,
              asset=asset, quantity=Decimal(qty), counter_asset=counter,
              counter_quantity=None if counter_qty is None else Decimal(counter_qty),
              eur_value=Decimal(eur), eur_fee=Decimal(fee), source_file="f.csv",
              source_row=2, raw_description=desc or kind.value, external_id=None,
              fingerprint=f"{kind.value}{asset}{qty}{at}{eur}".ljust(64, "x"))


def buy(asset, qty, eur, at="2026-01-01", venue="revolut"):
    return tx(Kind.BUY, asset, qty, eur, at, venue)


def sell(asset, qty, eur, at="2026-06-01", venue="revolut", fee="0"):
    return tx(Kind.SELL, asset, qty, eur, at, venue, fee=fee)


def test_partial_lot_consumption_leaves_remainder():
    r = run_fifo([buy("BTC", "1.0", "20000"), sell("BTC", "0.4", "12000")])
    assert r.disposals[0].eur_cost == Decimal("8000")
    assert r.disposals[0].gain == Decimal("4000")
    assert r.open_lots["BTC"][0].quantity == Decimal("0.6")


def test_oldest_lot_consumed_first_across_venues():
    r = run_fifo([buy("ETH", "1", "1000", at="2021-01-01", venue="cryptocom"),
                  buy("ETH", "1", "3000", at="2026-01-01", venue="revolut"),
                  sell("ETH", "1", "2000", at="2026-06-01")])
    assert r.disposals[0].gain == Decimal("1000")


def test_disposal_spanning_two_lots_sums_their_cost():
    r = run_fifo([buy("ETH", "1", "1000", at="2021-01-01"),
                  buy("ETH", "1", "3000", at="2026-01-01"),
                  sell("ETH", "2", "5000", at="2026-06-01")])
    assert r.disposals[0].eur_cost == Decimal("4000")
    assert len(r.disposals[0].matched) == 2


def test_disposal_without_lot_is_zero_basis_and_flagged():
    r = run_fifo([sell("DOGE", "100", "50")])
    assert r.disposals[0].eur_cost == Decimal("0")
    assert r.disposals[0].gain == Decimal("50")
    assert any(e.code == "MISSING_COST_BASIS" for e in r.exceptions)


def test_partial_shortfall_of_lots_is_also_flagged():
    r = run_fifo([buy("DOGE", "50", "10"), sell("DOGE", "100", "50")])
    assert any(e.code == "MISSING_COST_BASIS" for e in r.exceptions)
    assert r.disposals[0].eur_cost == Decimal("10")


def test_opening_balance_lot_is_used_and_marked_asserted():
    lot = Lot(acquired_utc=datetime(2020, 1, 1, tzinfo=UTC), asset="DOGE",
              quantity=Decimal("100"), eur_cost=Decimal("30"),
              origin_fingerprint="opening", asserted=True)
    r = run_fifo([sell("DOGE", "100", "50")], opening_balances=[lot])
    assert r.disposals[0].eur_cost == Decimal("30")
    assert r.disposals[0].matched[0][0].asserted is True
    assert not any(e.code == "MISSING_COST_BASIS" for e in r.exceptions)


def test_swap_is_a_disposal_and_an_acquisition_at_the_same_value():
    swap = tx(Kind.SWAP, "CRO", "1000", "150", at="2026-02-01",
              counter="BTC", counter_qty="0.0025")
    r = run_fifo([buy("CRO", "1000", "100", at="2026-01-01"), swap])
    assert r.disposals[0].asset == "CRO"
    assert r.disposals[0].gain == Decimal("50")
    assert r.open_lots["BTC"][0].eur_cost == Decimal("150")
    assert r.open_lots["BTC"][0].quantity == Decimal("0.0025")


def test_spending_crypto_is_a_disposal():
    r = run_fifo([buy("DOGE", "100", "10", at="2026-01-01"),
                  tx(Kind.SPEND, "DOGE", "100", "25", at="2026-03-01")])
    assert r.disposals[0].gain == Decimal("15")


def test_gift_is_a_disposal():
    r = run_fifo([buy("DOGE", "100", "10", at="2026-01-01"),
                  tx(Kind.GIFT, "DOGE", "100", "25", at="2026-03-01")])
    assert len(r.disposals) == 1


def test_fee_reduces_proceeds_on_a_disposal():
    r = run_fifo([buy("BTC", "1", "20000"), sell("BTC", "1", "30000", fee="100")])
    assert r.disposals[0].gain == Decimal("9900")


def test_income_at_market_creates_a_lot_and_an_income_item():
    reward = tx(Kind.REWARD, "XRP", "10", "8", at="2026-02-01", desc="Staking reward")
    decision = {reward.fingerprint: Decision("staking", Treatment.INCOME_AT_MARKET,
                                             True, False)}
    r = run_fifo([reward], decisions=decision)
    assert r.income[0].eur_value == Decimal("8")
    assert r.open_lots["XRP"][0].eur_cost == Decimal("8")


def test_rebate_treatment_creates_a_zero_basis_lot_and_no_income():
    cb = tx(Kind.CASHBACK, "CRO", "10", "2", at="2026-02-01", desc="Card Cashback")
    decision = {cb.fingerprint: Decision("cashback", Treatment.REBATE_ZERO_BASIS,
                                         False, True)}
    r = run_fifo([cb], decisions=decision)
    assert r.income == []
    assert r.open_lots["CRO"][0].eur_cost == Decimal("0")


def test_rebate_treatment_raises_the_later_gain():
    cb = tx(Kind.CASHBACK, "CRO", "10", "2", at="2026-02-01", desc="Card Cashback")
    disposal = sell("CRO", "10", "5", at="2026-07-01")
    rebate = run_fifo([cb, disposal], decisions={
        cb.fingerprint: Decision("cashback", Treatment.REBATE_ZERO_BASIS, False, True)})
    income = run_fifo([cb, disposal], decisions={
        cb.fingerprint: Decision("cashback", Treatment.INCOME_AT_MARKET, True, False)})
    assert rebate.disposals[0].gain > income.disposals[0].gain


def test_mining_lots_are_out_of_scope_when_disposed():
    mined = tx(Kind.MINING, "BTC", "0.1", "500", at="2026-01-01")
    r = run_fifo([mined, sell("BTC", "0.1", "900", at="2026-06-01")])
    assert r.disposals[0].in_scope is False


def test_matched_transfer_books_no_disposal_and_keeps_cost():
    out = tx(Kind.TRANSFER_OUT, "XRP", "1000", "800", at="2026-02-01")
    back = tx(Kind.TRANSFER_IN, "XRP", "999.5", "820", at="2026-05-01")
    txs = [buy("XRP", "1000", "500", at="2026-01-01"), out, back]
    r = run_fifo(txs, transfers=match_transfers(txs))
    assert r.disposals == []
    assert r.open_lots["XRP"][0].eur_cost == Decimal("500")
    assert r.open_lots["XRP"][0].quantity == Decimal("999.5")


def test_unmatched_incoming_transfer_is_flagged():
    into = tx(Kind.TRANSFER_IN, "SOL", "10", "600", at="2026-03-01")
    r = run_fifo([into], transfers=match_transfers([into]))
    assert any(e.code == "UNMATCHED_TRANSFER_IN" for e in r.exceptions)


def test_unknown_rows_are_flagged_not_silently_ignored():
    r = run_fifo([tx(Kind.UNKNOWN, "CRO", "1", "1")])
    assert any(e.code == "UNCLASSIFIED" for e in r.exceptions)


def test_non_events_change_nothing():
    r = run_fifo([tx(Kind.NON_EVENT, "CRO", "100", "10")])
    assert r.disposals == [] and r.income == [] and r.open_lots == {}


def test_conservation_lots_in_minus_consumed_equals_open():
    txs = [buy("ETH", "2", "2000", at="2021-01-01"),
           buy("ETH", "1", "3000", at="2026-01-01"),
           sell("ETH", "1.5", "4000", at="2026-06-01")]
    r = run_fifo(txs)
    acquired = Decimal("3")
    consumed = sum(q for d in r.disposals for _, q, _ in d.matched)
    open_qty = sum(l.quantity for l in r.open_lots["ETH"])
    assert acquired - consumed == open_qty


def test_income_without_a_euro_value_is_flagged_not_valued_at_zero():
    """A reward with no stated value must reach review, not vanish into zero."""
    reward = tx(Kind.REWARD, "ADA", "0.06482", "0", at="2026-02-01",
                desc="Staking reward")
    reward.eur_value = None
    decision = {reward.fingerprint: Decision("staking", Treatment.INCOME_AT_MARKET,
                                             True, False)}
    r = run_fifo([reward], decisions=decision)
    assert any(e.code == "MISSING_VALUE" for e in r.exceptions)
    assert r.income == []
    assert r.open_lots["ADA"][0].eur_cost == Decimal("0")


def test_a_disposal_without_a_euro_value_is_also_flagged():
    r = run_fifo([buy("BTC", "1", "20000"),
                  tx(Kind.SELL, "BTC", "1", "0", at="2026-06-01")]
                 )
    assert r.disposals
