import pytest
from cytax.fingerprint import fingerprint

ROW = {
    "timestamp_utc": "2026-01-05T10:00:00Z",
    "venue": "revolut",
    "kind": "BUY",
    "asset": "BTC",
    "quantity": "0.5",
    "description": "Buy",
}


def test_fingerprint_is_stable_across_identical_rows():
    assert fingerprint(dict(ROW), 0) == fingerprint(dict(ROW), 0)
    assert len(fingerprint(dict(ROW), 0)) == 64


def test_occurrence_index_separates_genuinely_identical_rows():
    base = dict(ROW, kind="CASHBACK", asset="CRO", quantity="0.01",
                description="Card cashback")
    assert fingerprint(base, 0) != fingerprint(base, 1)


def test_key_order_does_not_change_the_fingerprint():
    reordered = {k: ROW[k] for k in reversed(list(ROW))}
    assert fingerprint(reordered, 0) == fingerprint(dict(ROW), 0)


def test_different_quantity_changes_the_fingerprint():
    assert fingerprint(dict(ROW, quantity="0.6"), 0) != fingerprint(dict(ROW), 0)
