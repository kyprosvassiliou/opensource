from datetime import datetime, timezone
from decimal import Decimal

from cytax.fifo import FifoResult
from cytax.models import Disposal, ExceptionRow, IncomeItem, Lot
from cytax.tax import aggregate

UTC = timezone.utc


def disposal(gain, at="2026-06-01", in_scope=True, cost="100", fp="d" * 64):
    y, m, d = (int(p) for p in at.split("-")) if "T" not in at else (0, 0, 0)
    when = (datetime(y, m, d, tzinfo=UTC) if "T" not in at
            else datetime.fromisoformat(at.replace("Z", "+00:00")))
    return Disposal(timestamp_utc=when, asset="BTC", quantity=Decimal("1"),
                    eur_proceeds=Decimal(cost) + Decimal(gain), eur_fee=Decimal("0"),
                    matched=[], eur_cost=Decimal(cost),
                    gain=Decimal(gain), in_scope=in_scope, fingerprint=fp)


def result(*disposals, income=(), exceptions=()):
    return FifoResult(disposals=list(disposals), income=list(income),
                      open_lots={}, exceptions=list(exceptions))


def test_losses_offset_gains_within_the_same_year():
    s = aggregate(result(disposal("1000", fp="a" * 64),
                         disposal("-400", fp="b" * 64)), 2026)
    assert s.net_gain == Decimal("600")
    assert s.tax_due == Decimal("48.00")


def test_net_loss_year_produces_zero_tax():
    s = aggregate(result(disposal("-500")), 2026)
    assert s.net_gain == Decimal("-500")
    assert s.tax_due == Decimal("0.00")


def test_a_loss_does_not_carry_forward_into_the_next_year():
    r = result(disposal("-500", at="2026-06-01", fp="a" * 64),
               disposal("1000", at="2027-06-01", fp="b" * 64))
    assert aggregate(r, 2026).net_gain == Decimal("-500")
    assert aggregate(r, 2027).net_gain == Decimal("1000")


def test_other_years_are_excluded():
    r = result(disposal("1000", at="2025-06-01"))
    assert aggregate(r, 2026).net_gain == Decimal("0")


def test_mining_is_excluded_from_the_eight_percent_pot():
    s = aggregate(result(disposal("400", in_scope=False)), 2026)
    assert s.excluded_mining == Decimal("400")
    assert s.net_gain == Decimal("0")
    assert s.tax_due == Decimal("0.00")


def test_income_is_reported_by_category_and_not_in_net_gain():
    income = [IncomeItem(datetime(2026, 3, 1, tzinfo=UTC), "interest", "CRO",
                         Decimal("1"), Decimal("62"), "i" * 64)]
    s = aggregate(result(income=income), 2026)
    assert s.income_by_category["interest"] == Decimal("62")
    assert s.net_gain == Decimal("0")


def test_income_from_another_year_is_excluded():
    income = [IncomeItem(datetime(2025, 3, 1, tzinfo=UTC), "interest", "CRO",
                         Decimal("1"), Decimal("62"), "i" * 64)]
    assert aggregate(result(income=income), 2026).income_by_category == {}


def test_year_boundary_uses_nicosia_local_time():
    # 2026-12-31 23:30 UTC is 2027-01-01 01:30 in Nicosia
    late = disposal("100", at="2026-12-31T23:30:00Z")
    assert aggregate(result(late), 2026).net_gain == Decimal("0")
    assert aggregate(result(late), 2027).net_gain == Decimal("100")


def test_proceeds_and_cost_are_totalled():
    s = aggregate(result(disposal("1000", cost="500")), 2026)
    assert s.proceeds == Decimal("1500") and s.cost == Decimal("500")


def test_missing_basis_marks_the_year_provisional():
    exc = [ExceptionRow("MISSING_COST_BASIS", "d" * 64, "no lot")]
    s = aggregate(result(disposal("1000"), exceptions=exc), 2026)
    assert s.provisional is True
    assert s.missing_basis_count == 1


def test_a_clean_year_is_still_provisional_only_if_flagged():
    s = aggregate(result(disposal("1000")), 2026)
    assert s.provisional is False and s.missing_basis_count == 0


def test_missing_basis_share_reports_how_much_of_the_gain_is_affected():
    exc = [ExceptionRow("MISSING_COST_BASIS", "a" * 64, "no lot")]
    s = aggregate(result(disposal("750", fp="a" * 64),
                         disposal("250", fp="b" * 64), exceptions=exc), 2026)
    assert s.missing_basis_share == Decimal("0.75")


def test_tax_is_rounded_to_cents_half_up():
    s = aggregate(result(disposal("100.07")), 2026)
    assert s.tax_due == Decimal("8.01")
