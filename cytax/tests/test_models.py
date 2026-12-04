from datetime import datetime, timezone
from decimal import Decimal
import pytest
from cytax.models import Kind, Tx, Lot, Disposal, ExceptionRow


def make_tx(**kw):
    base = dict(
        timestamp_utc=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
        venue="revolut", kind=Kind.BUY, asset="BTC",
        quantity=Decimal("0.5"), counter_asset=None, counter_quantity=None,
        eur_value=Decimal("20000"), eur_fee=Decimal("0"),
        source_file="a.csv", source_row=2, raw_description="Buy",
        external_id=None, fingerprint="f" * 64,
    )
    base.update(kw)
    return Tx(**base)


def test_quantity_must_be_decimal_not_float():
    with pytest.raises(TypeError):
        make_tx(quantity=0.5)


def test_eur_value_must_be_decimal_not_float():
    with pytest.raises(TypeError):
        make_tx(eur_value=20000.0)


def test_kind_has_every_vocabulary_member():
    expected = {"BUY", "SELL", "SWAP", "SPEND", "GIFT", "REWARD", "INTEREST",
                "CASHBACK", "AIRDROP", "TRANSFER_IN", "TRANSFER_OUT",
                "MINING", "REVERSAL", "NON_EVENT", "UNKNOWN"}
    assert {k.name for k in Kind} == expected


def test_disposal_defaults_to_in_scope():
    d = Disposal(
        timestamp_utc=datetime(2026, 6, 1, tzinfo=timezone.utc), asset="BTC",
        quantity=Decimal("1"), eur_proceeds=Decimal("100"),
        eur_fee=Decimal("0"), matched=[], eur_cost=Decimal("40"),
        gain=Decimal("60"),
    )
    assert d.in_scope is True


def test_lot_defaults_to_not_asserted():
    lot = Lot(acquired_utc=datetime(2021, 1, 1, tzinfo=timezone.utc),
              asset="ETH", quantity=Decimal("1"), eur_cost=Decimal("1000"),
              origin_fingerprint="a" * 64)
    assert lot.asserted is False


def test_exception_row_carries_code_and_detail():
    e = ExceptionRow(code="MISSING_COST_BASIS", fingerprint="b" * 64,
                     detail="no lot for DOGE")
    assert e.code == "MISSING_COST_BASIS" and "DOGE" in e.detail
