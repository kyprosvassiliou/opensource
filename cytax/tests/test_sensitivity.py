from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.classify import classify
from cytax.ingest import Ledger, RowAccounting
from cytax.models import Kind, Tx
from cytax.policy import Policy, Treatment
from cytax.sensitivity import sensitivity

POLICY = Policy.load(Path("policy.toml"))
UTC = timezone.utc


def tx(kind, asset, qty, eur, at="2026-02-01", desc="", fp=None):
    y, m, d = (int(p) for p in at.split("-"))
    return Tx(timestamp_utc=datetime(y, m, d, tzinfo=UTC), venue="cryptocom",
              kind=kind, asset=asset, quantity=Decimal(qty), counter_asset=None,
              counter_quantity=None, eur_value=Decimal(eur), eur_fee=Decimal("0"),
              source_file="f.csv", source_row=2,
              raw_description=desc or kind.value, external_id=None,
              fingerprint=(fp or f"{kind.value}{asset}{at}{eur}").ljust(64, "x"))


def scenario():
    txs = [
        tx(Kind.CASHBACK, "CRO", "100", "20", at="2026-02-01", desc="Card Cashback"),
        tx(Kind.REWARD, "CRO", "10", "2", at="2026-02-02", desc="Staking reward"),
        tx(Kind.SELL, "CRO", "110", "50", at="2026-07-01"),
    ]
    return classify(Ledger(txs, RowAccounting()), POLICY, {})


def rows_by_combo(rows):
    return {tuple(sorted((k, v.value) for k, v in r.policy_combination.items())): r
            for r in rows}


def test_every_combination_of_two_categories_is_present():
    rows = sensitivity(scenario(), 2026, ["cashback", "staking"], policy=POLICY)
    assert len(rows) == 9
    assert len(rows_by_combo(rows)) == 9


def test_rebate_policy_raises_gain_and_lowers_income_versus_income_policy():
    rows = rows_by_combo(sensitivity(scenario(), 2026, ["cashback"], policy=POLICY))
    rebate = rows[(("cashback", "rebate_zero_basis"),)]
    income = rows[(("cashback", "income_at_market"),)]
    assert rebate.net_gain > income.net_gain
    assert rebate.total_income < income.total_income


def test_not_income_market_basis_keeps_the_gain_but_drops_the_income():
    rows = rows_by_combo(sensitivity(scenario(), 2026, ["cashback"], policy=POLICY))
    neither = rows[(("cashback", "not_income_market_basis"),)]
    income = rows[(("cashback", "income_at_market"),)]
    assert neither.net_gain == income.net_gain
    assert neither.total_income < income.total_income


def test_tax_due_tracks_the_net_gain():
    for row in sensitivity(scenario(), 2026, ["cashback"], policy=POLICY):
        expected = max(row.net_gain, Decimal("0")) * Decimal("0.08")
        assert abs(row.tax_due - expected) <= Decimal("0.01")


def test_single_category_gives_three_rows():
    assert len(sensitivity(scenario(), 2026, ["interest"], policy=POLICY)) == 3


def test_opening_balances_are_not_depleted_between_combinations():
    """Each combination must start from the same opening lots.

    run_fifo consumes lots in place, so passing the same Lot objects into
    every iteration would leave later combinations with nothing to match
    against and silently inflate the gain.
    """
    from cytax.models import Lot

    lot = Lot(acquired_utc=datetime(2020, 1, 1, tzinfo=UTC), asset="CRO",
              quantity=Decimal("200"), eur_cost=Decimal("80"),
              origin_fingerprint="opening", asserted=True)
    rows = sensitivity(scenario(), 2026, ["cashback"], policy=POLICY,
                       opening_balances=[lot])
    assert lot.quantity == Decimal("200"), "opening lot was consumed in place"
    assert lot.eur_cost == Decimal("80")
    # every combination disposes the same 110 CRO against the same lot
    assert len({r.net_gain for r in rows}) == 1
