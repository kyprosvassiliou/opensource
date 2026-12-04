from datetime import datetime, timezone
from decimal import Decimal

from cytax.models import Kind, Tx
from cytax.transfers import match_transfers


def tx(kind, asset, qty, venue="revolut", at="2026-02-01", fp=None):
    y, m, d = (int(p) for p in at.split("-"))
    return Tx(timestamp_utc=datetime(y, m, d, tzinfo=timezone.utc), venue=venue,
              kind=kind, asset=asset, quantity=Decimal(qty), counter_asset=None,
              counter_quantity=None, eur_value=Decimal("1"), eur_fee=Decimal("0"),
              source_file="f.csv", source_row=2, raw_description=kind.value,
              external_id=None, fingerprint=fp or f"{kind.value}{asset}{qty}{at}".ljust(64, "x"))


def test_same_venue_out_and_back_matches_through_suspense():
    out = tx(Kind.TRANSFER_OUT, "XRP", "1000", at="2026-02-01")
    back = tx(Kind.TRANSFER_IN, "XRP", "999.5", at="2026-05-01")
    r = match_transfers([out, back])
    assert r.pairs == [(out, back)]
    assert r.unmatched_out == [] and r.unmatched_in == []


def test_cross_venue_out_and_in_also_matches():
    out = tx(Kind.TRANSFER_OUT, "XRP", "1000", venue="cryptocom", at="2026-02-01")
    into = tx(Kind.TRANSFER_IN, "XRP", "999.9", venue="revolut", at="2026-02-03")
    assert match_transfers([out, into]).pairs == [(out, into)]


def test_shortfall_beyond_tolerance_does_not_match():
    r = match_transfers([tx(Kind.TRANSFER_OUT, "XRP", "1000", at="2026-02-01"),
                         tx(Kind.TRANSFER_IN, "XRP", "500", at="2026-02-02")])
    assert r.pairs == []
    assert len(r.unmatched_out) == 1 and len(r.unmatched_in) == 1


def test_receiving_more_than_was_sent_does_not_match():
    r = match_transfers([tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-02-01"),
                         tx(Kind.TRANSFER_IN, "XRP", "150", at="2026-02-02")])
    assert r.pairs == []


def test_a_different_asset_never_matches():
    r = match_transfers([tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-02-01"),
                         tx(Kind.TRANSFER_IN, "SOL", "100", at="2026-02-02")])
    assert r.pairs == []


def test_incoming_before_the_outgoing_leg_does_not_match():
    r = match_transfers([tx(Kind.TRANSFER_IN, "XRP", "99", at="2026-01-01"),
                         tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-02-01")])
    assert r.pairs == []


def test_outside_the_window_does_not_match():
    r = match_transfers([tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-01-01"),
                         tx(Kind.TRANSFER_IN, "XRP", "99", at="2026-09-01")],
                        window_days=30)
    assert r.pairs == []


def test_unmatched_incoming_is_reported_not_assumed_zero_cost():
    r = match_transfers([tx(Kind.TRANSFER_IN, "SOL", "10", at="2026-03-01")])
    assert len(r.unmatched_in) == 1 and r.pairs == []


def test_oldest_outgoing_leg_is_matched_first():
    first = tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-01-01", fp="o1".ljust(64, "x"))
    second = tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-02-01", fp="o2".ljust(64, "x"))
    back = tx(Kind.TRANSFER_IN, "XRP", "99.9", at="2026-03-01", fp="i1".ljust(64, "x"))
    r = match_transfers([first, second, back])
    assert r.pairs == [(first, back)]
    assert r.unmatched_out == [second]


def test_an_outgoing_leg_matches_at_most_once():
    out = tx(Kind.TRANSFER_OUT, "XRP", "100", at="2026-01-01", fp="o".ljust(64, "x"))
    a = tx(Kind.TRANSFER_IN, "XRP", "99.9", at="2026-02-01", fp="i1".ljust(64, "x"))
    b = tx(Kind.TRANSFER_IN, "XRP", "99.9", at="2026-03-01", fp="i2".ljust(64, "x"))
    r = match_transfers([out, a, b])
    assert len(r.pairs) == 1 and r.unmatched_in == [b]


def test_network_fee_is_the_shortfall_in_coin_units():
    out = tx(Kind.TRANSFER_OUT, "XRP", "1000", at="2026-02-01")
    back = tx(Kind.TRANSFER_IN, "XRP", "999.5", at="2026-05-01")
    r = match_transfers([out, back])
    assert r.fee_for(out) == Decimal("0.5")
