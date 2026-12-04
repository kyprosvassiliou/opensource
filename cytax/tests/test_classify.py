from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.classify import (apply_overrides, classify, read_overrides,
                            write_review)
from cytax.ingest import Ledger, RowAccounting
from cytax.models import Kind, Tx
from cytax.policy import Policy, Treatment

POLICY = Policy.load(Path("policy.toml"))


def tx(kind=Kind.BUY, fp="a" * 64, desc="Buy", asset="BTC"):
    return Tx(timestamp_utc=datetime(2026, 1, 1, tzinfo=timezone.utc),
              venue="revolut", kind=kind, asset=asset,
              quantity=Decimal("1"), counter_asset=None, counter_quantity=None,
              eur_value=Decimal("10"), eur_fee=Decimal("0"),
              source_file="a.csv", source_row=2, raw_description=desc,
              external_id=None, fingerprint=fp)


def ledger(*txs):
    return Ledger(list(txs), RowAccounting())


def test_unknown_kind_rows_go_to_review():
    c = classify(ledger(tx(Kind.UNKNOWN, desc="Mystery")), POLICY, {})
    assert [t.kind for t in c.needs_review] == [Kind.UNKNOWN]


def test_known_rows_do_not_go_to_review():
    assert classify(ledger(tx()), POLICY, {}).needs_review == []


def test_staking_rewards_are_categorised_apart_from_other_rewards():
    c = classify(ledger(tx(Kind.REWARD, fp="b" * 64, desc="Staking reward"),
                        tx(Kind.REWARD, fp="c" * 64, desc="Learn reward")),
                 POLICY, {})
    assert c.category["b" * 64] == "staking"
    assert c.category["c" * 64] == "rewards"


def test_income_at_market_records_income_and_a_market_value_basis():
    c = classify(ledger(tx(Kind.CASHBACK, desc="Card Cashback")), POLICY, {})
    d = c.decision["a" * 64]
    assert d.is_income is True and d.zero_basis is False


def test_rebate_policy_makes_cashback_not_income_with_a_zero_basis():
    policy = POLICY.with_treatment("cashback", Treatment.REBATE_ZERO_BASIS)
    c = classify(ledger(tx(Kind.CASHBACK, desc="Card Cashback")), policy, {})
    d = c.decision["a" * 64]
    assert d.is_income is False and d.zero_basis is True


def test_not_income_market_basis_keeps_the_basis_but_drops_the_income():
    policy = POLICY.with_treatment("cashback", Treatment.NOT_INCOME_MARKET_BASIS)
    d = classify(ledger(tx(Kind.CASHBACK)), policy, {}).decision["a" * 64]
    assert d.is_income is False and d.zero_basis is False


def test_override_is_applied_on_rerun_by_fingerprint():
    c = classify(ledger(tx(Kind.UNKNOWN)), POLICY, {"a" * 64: Kind.GIFT})
    assert c.transactions[0].kind is Kind.GIFT
    assert c.needs_review == []


def test_orphaned_override_is_reported_loudly():
    report = apply_overrides([tx()], {"d" * 64: Kind.GIFT})
    assert report.applied == 0
    assert report.orphaned == ["d" * 64]


def test_review_file_round_trips(tmp_path):
    """Write the review file, fill in a correction, read it back, re-run."""
    path = tmp_path / "review.csv"
    c = classify(ledger(tx(Kind.UNKNOWN, desc="Mystery")), POLICY, {})
    write_review(path, c.needs_review)

    rows = path.read_text().splitlines()
    assert rows[0].split(",")[4] == "corrected_kind"
    fields = rows[1].split(",")
    fields[4] = "GIFT"
    path.write_text(rows[0] + "\n" + ",".join(fields) + "\n")

    overrides = read_overrides(path)
    assert overrides == {"a" * 64: Kind.GIFT}
    again = classify(ledger(tx(Kind.UNKNOWN, desc="Mystery")), POLICY, overrides)
    assert again.transactions[0].kind is Kind.GIFT and again.needs_review == []


def test_read_overrides_returns_the_corrected_kind(tmp_path):
    path = tmp_path / "review.csv"
    path.write_text(
        "fingerprint,timestamp_utc,venue,proposed_kind,corrected_kind,asset,"
        "quantity,eur_value,raw_description\n"
        f"{'a' * 64},2026-01-01T00:00:00+00:00,revolut,UNKNOWN,GIFT,BTC,1,10,Mystery\n")
    assert read_overrides(path) == {"a" * 64: Kind.GIFT}


def test_blank_corrected_kind_is_not_an_override(tmp_path):
    path = tmp_path / "review.csv"
    path.write_text(
        "fingerprint,timestamp_utc,venue,proposed_kind,corrected_kind,asset,"
        "quantity,eur_value,raw_description\n"
        f"{'a' * 64},2026-01-01T00:00:00+00:00,revolut,UNKNOWN,,BTC,1,10,Mystery\n")
    assert read_overrides(path) == {}
