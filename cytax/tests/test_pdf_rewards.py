from datetime import date
from decimal import Decimal

from cytax.pdf_rewards import extract_reward_values

SAMPLE = """
Transaction statement (only acquisitions via Staking)
Receipt date      Description and symbol                Units received   Unit price     Received value                  Fees

27.09.24          ADA                                   0.06482          €0.37          €0.02                          €0.01
                                                                         $0.41          $0.03                            $0.01


02.10.24          ADA                                   0.072881         €0.33          €0.02                          €0.01
                                                                         $0.36          $0.03                            $0.01


11.03.26          SUI                                   1.234567         €2.50          €3.09                          €0.00
                                                                         $2.70          $3.33                            $0.00
"""


def test_extracts_one_row_per_staking_receipt():
    rows = extract_reward_values(SAMPLE)
    assert len(rows) == 3


def test_extracts_date_asset_units_and_euro_value():
    row = extract_reward_values(SAMPLE)[0]
    assert row.receipt_date == date(2024, 9, 27)
    assert row.asset == "ADA"
    assert row.units == Decimal("0.06482")
    assert row.unit_price_eur == Decimal("0.37")
    assert row.value_eur == Decimal("0.02")
    assert row.fee_eur == Decimal("0.01")


def test_two_digit_year_resolves_to_this_century():
    assert extract_reward_values(SAMPLE)[2].receipt_date == date(2026, 3, 11)


def test_dollar_lines_are_ignored():
    assets = {r.asset for r in extract_reward_values(SAMPLE)}
    assert assets == {"ADA", "SUI"}


def test_computed_value_is_available_for_precision():
    """Revolut rounds the stated value to cents; units x unit price does not."""
    row = extract_reward_values(SAMPLE)[2]
    assert row.computed_value_eur == Decimal("1.234567") * Decimal("2.50")


FULL = """
Transaction statement (only sales)
Date       Description and symbol   Units sold   Unit price   Value   Fees

01.02.25          BTC          0.50000          €50000.00          €25000.00          €10.00

Transaction statement (only acquisitions via Learn & Earn)
Receipt date      Description and symbol   Units received   Unit price   Received value   Fees

05.05.25          SOL          0.250000          €60.00          €15.00          €0.00

Transaction statement (only acquisitions via Staking)
Receipt date      Description and symbol   Units received   Unit price   Received value   Fees

11.03.26          SUI          1.234567          €2.50          €3.09          €0.00

Information about Crypto statement
"""


def test_only_reward_sections_are_read_not_sales_or_purchases():
    """The sales and acquisitions tables share the same column shape."""
    rows = extract_reward_values(FULL)
    assert {r.asset for r in rows} == {"SOL", "SUI"}
    assert all(r.value_eur < Decimal("100") for r in rows)


def test_learn_and_earn_rewards_are_included():
    rows = extract_reward_values(FULL)
    assert any(r.asset == "SOL" and r.value_eur == Decimal("15.00") for r in rows)
