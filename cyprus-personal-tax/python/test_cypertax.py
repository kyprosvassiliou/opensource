"""Tests for the Cyprus 2026 personal tax engine. Run: pytest -q
Also runnable without pytest: python test_cypertax.py
"""
import cypertax as cx
from cypertax import Person, compute


def approx(a, b, tol=0.01):
    assert abs(a - b) <= tol, f"got {a}, want {b}"


def test_brackets_edges():
    approx(cx.pit_by_bands(0), 0)
    approx(cx.pit_by_bands(22_000), 0)
    approx(cx.pit_by_bands(32_000), 2_000)
    approx(cx.pit_by_bands(42_000), 4_500)
    approx(cx.pit_by_bands(72_000), 13_500)
    approx(cx.pit_by_bands(100_000), 13_500 + 28_000 * 0.35)


def test_child_deduction():
    approx(cx.child_deduction(0), 0)
    approx(cx.child_deduction(1), 1_000)
    approx(cx.child_deduction(2), 2_250)
    approx(cx.child_deduction(3), 3_750)
    approx(cx.child_deduction(5), 6_750)          # 1000+1250+1500+1500+1500
    approx(cx.child_deduction(2, single_parent=True), 4_500)


def test_family_limits():
    approx(cx.family_limit(0), 100_000)
    approx(cx.family_limit(2), 100_000)
    approx(cx.family_limit(3), 150_000)
    approx(cx.family_limit(5), 200_000)
    approx(cx.family_limit(0, living_alone=True), 40_000)


def test_employee_30k():
    r = compute(Person(employment_income=30_000))
    approx(r.sic, 2_640.00)
    approx(r.gesy, 795.00)
    approx(r.taxable, 26_565.00)
    approx(r.total_tax, 913.00)
    approx(r.net, 25_652.00)


def test_employee_100k_sic_cap():
    r = compute(Person(employment_income=100_000))
    approx(r.sic, 0.088 * 68_904)                  # 6,063.552 — cap applies
    approx(r.gesy, 2_650.00)
    approx(r.taxable, 100_000 - 6_063.552 - 2_650)
    approx(r.total_tax, 13_500 + (r.taxable - 72_000) * 0.35)


def test_family_deductions_applied():
    r = compute(Person(employment_income=45_000, children=2, housing_paid=3_500,
                       green_paid=1_800, family_gross_income=90_000))
    approx(r.deduction_children, 2_250)
    approx(r.deduction_housing, 2_000)             # capped
    approx(r.deduction_green, 1_000)               # capped
    approx(r.taxable, 45_000 - 3_960 - 1_192.50 - 5_250)
    approx(r.total_tax, 2_000 + (r.taxable - 32_000) * 0.25)


def test_family_cliff_is_hard():
    base = dict(employment_income=45_000, children=2, housing_paid=2_000,
                green_paid=1_000, home_insurance_paid=400)
    ok = compute(Person(**base, family_gross_income=100_000))
    over = compute(Person(**base, family_gross_income=100_001))
    approx(ok.deduction_children, 2_250)
    approx(over.deduction_children, 0)
    approx(over.deduction_housing, 0)
    approx(over.deduction_green, 0)
    approx(over.deduction_home_insurance, 400)     # the EUR 500 one survives the cliff
    assert over.total_tax > ok.total_tax


def test_living_alone_limit():
    r = compute(Person(employment_income=41_000, housing_paid=2_000, living_alone=True))
    approx(r.deduction_housing, 0)                 # 41k > 40k limit


def test_self_employed_40k():
    r = compute(Person(self_employed_income=40_000))
    approx(r.sic, 6_640.00)                        # 16.6%
    approx(r.gesy, 1_600.00)                       # 4%
    approx(r.taxable, 31_760.00)
    approx(r.total_tax, (31_760 - 22_000) * 0.20)


def test_expat_50pct():
    r = compute(Person(employment_income=80_000, expat_exemption="50pct"))
    approx(r.exempt, 40_000)
    approx(r.sic, 0.088 * 68_904)                  # SIC/GeSY on full pay
    approx(r.gesy, 2_120.00)
    approx(r.taxable, 80_000 - 40_000 - 6_063.552 - 2_120)
    approx(r.total_tax, (r.taxable - 22_000) * 0.20)


def test_expat_50pct_below_threshold_not_applied():
    r = compute(Person(employment_income=50_000, expat_exemption="50pct"))
    approx(r.exempt, 0)
    assert any("55,000" in w for w in r.warnings)


def test_expat_25pct_cap():
    r = compute(Person(employment_income=200_000, expat_exemption="25pct"))
    approx(r.exempt, 25_000)                       # capped, not 50,000


def test_expat_20pct_cap():
    r = compute(Person(employment_income=60_000, expat_exemption="20pct"))
    approx(r.exempt, 8_550)                        # capped, not 12,000


def test_foreign_pension_flat_election():
    # 30,000 pension alone: flat = (30,000-5,000)*5% = 1,250
    # bands: taxable 30,000 - gesy 795 = 29,205 -> tax 1,441 -> flat wins
    r = compute(Person(foreign_pension=30_000))
    assert r.pension_flat_elected
    approx(r.tax_pension_flat, 1_250.00)
    approx(r.gesy, 795.00)
    approx(r.total_tax, 1_250.00)


def test_foreign_pension_small_stays_in_bands():
    # 10,000 pension alone: bands tax = 0 (< 22,000) beats flat 250
    r = compute(Person(foreign_pension=10_000))
    assert not r.pension_flat_elected
    approx(r.total_tax, 0)


def test_gesy_cap_combined():
    r = compute(Person(employment_income=150_000, rental_income=60_000))
    # employee base fills 150k, only 30k of rent fits under the 180k cap
    approx(r.gesy, 150_000 * 0.0265 + 30_000 * 0.0265)


def test_insurance_one_fifth_cap():
    r = compute(Person(employment_income=30_000, life_insurance_paid=10_000))
    # chargeable 30,000 -> cap 6,000 < sic+gesy+10,000 = 13,435... but never below sic+gesy
    approx(r.deduction_insurances, 6_000.00)
    assert any("1/5" in w for w in r.warnings)


def test_zero_income():
    r = compute(Person())
    approx(r.net, 0)
    approx(r.total_tax, 0)


if __name__ == "__main__":
    import sys
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    print(f"\n{failed} failures")
    sys.exit(1 if failed else 0)
