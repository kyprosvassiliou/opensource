from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import pytest

from cytax.models import Kind
from cytax.parsers.revolut_crypto import parse, matches, UnknownKindError

FIX = Path("tests/fixtures/revolut_crypto_sample.csv")
BAD = Path("tests/fixtures/revolut_crypto_unknown_type.csv")


def by_kind(txs, kind):
    return [t for t in txs if t.kind is kind]


def test_parses_buy_with_euro_symbol_and_long_date():
    tx = parse(FIX)[0]
    assert tx.kind is Kind.BUY
    assert tx.asset == "LTC"
    assert tx.quantity == Decimal("0.09178156")
    assert tx.eur_value == Decimal("22.63")
    assert tx.eur_fee == Decimal("0.00")
    assert tx.timestamp_utc == datetime(2017, 12, 16, 19, 53, 3, tzinfo=timezone.utc)


def test_summer_date_uses_eest_offset():
    sell = by_kind(parse(FIX), Kind.SELL)[0]
    # 5 Jun 2026 2:15 PM Nicosia (EEST, +3) is 11:15 UTC
    assert sell.timestamp_utc == datetime(2026, 6, 5, 11, 15, tzinfo=timezone.utc)


def test_staking_and_learn_rewards_map_to_reward_kind():
    assert len(by_kind(parse(FIX), Kind.REWARD)) == 2


def test_send_and_receive_map_to_transfer_kinds():
    txs = parse(FIX)
    assert len(by_kind(txs, Kind.TRANSFER_OUT)) == 1
    assert len(by_kind(txs, Kind.TRANSFER_IN)) == 1


def test_stake_is_a_non_event_and_payment_is_a_spend():
    txs = parse(FIX)
    assert len(by_kind(txs, Kind.NON_EVENT)) == 1
    assert len(by_kind(txs, Kind.SPEND)) == 1


def test_fee_is_captured_on_a_sell():
    assert by_kind(parse(FIX), Kind.SELL)[0].eur_fee == Decimal("1.50")


def test_every_row_gets_a_distinct_fingerprint():
    txs = parse(FIX)
    assert len({t.fingerprint for t in txs}) == len(txs)


def test_unknown_type_raises_naming_the_value():
    with pytest.raises(UnknownKindError, match="Rebate"):
        parse(BAD)


def test_matches_accepts_the_revolut_header_and_rejects_others():
    assert matches(["Symbol", "Type", "Quantity", "Price", "Value", "Fees", "Date"])
    assert not matches(["Date", "Ticker", "Type", "Quantity"])


def test_missing_value_column_is_none_not_zero(tmp_path):
    """Revolut staking rows ship with Price/Value/Fees empty.

    Reading that as EUR 0.00 silently values real income at nothing.
    """
    path = tmp_path / "r.csv"
    path.write_text(
        "Symbol,Type,Quantity,Price,Value,Fees,Date\n"
        'ADA,Staking reward,0.06482,,,,"Sep 27, 2024, 4:53:08 AM"\n')
    tx = parse(path)[0]
    assert tx.eur_value is None
    assert tx.eur_fee == Decimal("0")
