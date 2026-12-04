from datetime import datetime, timezone
from decimal import Decimal

from cytax.ingest import Ledger, RowAccounting
from cytax.models import Kind, Tx
from cytax.overlay import apply_reward_values, read_reward_values

UTC = timezone.utc


def reward(at, asset, qty, fp):
    return Tx(timestamp_utc=at, venue="revolut", kind=Kind.REWARD, asset=asset,
              quantity=Decimal(qty), counter_asset=None, counter_quantity=None,
              eur_value=None, eur_fee=Decimal("0"), source_file="r.csv",
              source_row=2, raw_description="Staking reward", external_id=None,
              fingerprint=fp.ljust(64, "x"))


OVERLAY = {("2026-03-11", "SUI", "1.234567"): (Decimal("3.09"), Decimal("0"))}


def test_overlay_fills_a_missing_value():
    tx = reward(datetime(2026, 3, 11, 10, tzinfo=UTC), "SUI", "1.234567", "a")
    report = apply_reward_values([tx], OVERLAY)
    assert tx.eur_value == Decimal("3.09")
    assert report.filled == 1 and report.unmatched == 0


def test_overlay_matches_on_nicosia_local_date():
    """A reward at 23:30 UTC is already the next day in Nicosia."""
    tx = reward(datetime(2026, 3, 10, 23, 30, tzinfo=UTC), "SUI", "1.234567", "b")
    apply_reward_values([tx], OVERLAY)
    assert tx.eur_value == Decimal("3.09")


def test_overlay_never_overwrites_a_stated_value():
    tx = reward(datetime(2026, 3, 11, 10, tzinfo=UTC), "SUI", "1.234567", "c")
    tx.eur_value = Decimal("99.00")
    apply_reward_values([tx], OVERLAY)
    assert tx.eur_value == Decimal("99.00")


def test_rows_the_overlay_does_not_cover_are_counted():
    tx = reward(datetime(2026, 4, 1, 10, tzinfo=UTC), "ADA", "5", "d")
    report = apply_reward_values([tx], OVERLAY)
    assert tx.eur_value is None
    assert report.unmatched == 1


def test_reward_values_file_round_trips(tmp_path):
    path = tmp_path / "reward_values.csv"
    path.write_text("date,asset,quantity,eur_value,eur_fee\n"
                    "2026-03-11,SUI,1.234567,3.09,0\n")
    assert read_reward_values(path) == OVERLAY


def test_overlay_falls_back_to_the_neighbouring_day():
    """Revolut's PDF date and the CSV timestamp can differ by a day."""
    tx = reward(datetime(2026, 3, 12, 10, tzinfo=UTC), "SUI", "1.234567", "e")
    report = apply_reward_values([tx], OVERLAY)
    assert tx.eur_value == Decimal("3.09") and report.filled == 1


def test_the_fallback_still_requires_the_same_asset_and_quantity():
    tx = reward(datetime(2026, 3, 12, 10, tzinfo=UTC), "ADA", "1.234567", "f")
    apply_reward_values([tx], OVERLAY)
    assert tx.eur_value is None


def test_one_overlay_entry_is_not_used_twice():
    a = reward(datetime(2026, 3, 11, 10, tzinfo=UTC), "SUI", "1.234567", "g")
    b = reward(datetime(2026, 3, 11, 11, tzinfo=UTC), "SUI", "1.234567", "h")
    report = apply_reward_values([a, b], dict(OVERLAY))
    assert report.filled == 1 and report.unmatched == 1
