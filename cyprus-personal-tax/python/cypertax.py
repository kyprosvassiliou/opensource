"""Cyprus personal income tax engine — tax year 2026.

Implements the 2026 tax reform (Law N.244(I)/2025, in force 1 Jan 2026):
new brackets, Art. 14B family deductions with hard income limits, SIC,
GeSY, expat exemptions (Art. 8(21A)/(23A)/(21B)) and the foreign-pension
flat-rate option.

Everything is pure computation on explicit inputs. No network, no files.
This is a calculator, NOT tax advice.

Sources: N.244(I)/2025; Cyprus Tax Department reform FAQ (11.05.2026);
PwC Cyprus Tax Summaries 2026; KPMG Cyprus insurable-earnings alert 2026.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ------------------------------------------------------------------ constants
BRACKETS_2026: list[tuple[float, float, float]] = [
    (0.0,      22_000.0, 0.00),
    (22_000.0, 32_000.0, 0.20),
    (32_000.0, 42_000.0, 0.25),
    (42_000.0, 72_000.0, 0.30),
    (72_000.0, float("inf"), 0.35),
]

SIC_RATE_EMPLOYEE = 0.088          # employee share
SIC_RATE_SELF = 0.166              # self-employed
SIC_CAP_ANNUAL = 68_904.0          # max insurable earnings 2026 (EUR/year)

GESY_RATE_EMPLOYEE = 0.0265
GESY_RATE_SELF = 0.04
GESY_RATE_OTHER = 0.0265           # pensions, rents, dividends, interest
GESY_CAP_ANNUAL = 180_000.0        # per-person income cap

CHILD_STEPS = (1_000.0, 1_250.0, 1_500.0)   # 3rd amount repeats for 4th, 5th, ...
HOUSING_CAP = 2_000.0              # combined mortgage interest + rent, per person
GREEN_CAP = 1_000.0                # per person, per year (carry-forward not modelled)
HOME_INSURANCE_CAP = 500.0         # natural-disaster home insurance; no income limit

FAMILY_LIMIT_0_2 = 100_000.0       # hard cut-offs, not tapers
FAMILY_LIMIT_3_4 = 150_000.0
FAMILY_LIMIT_5P = 200_000.0
SINGLE_ALONE_LIMIT = 40_000.0

INSURANCE_CAP_FRACTION = 1 / 5     # SIC+GeSY+life/provident <= 1/5 of chargeable income

FOREIGN_PENSION_FLAT_RATE = 0.05   # optional flat 5% ...
FOREIGN_PENSION_ALLOWANCE = 5_000.0  # ... on the amount above EUR 5,000 (2026 reform)

# expat exemptions: name -> (rate, annual cap)
EXPAT_EXEMPTIONS: dict[str, tuple[float, float]] = {
    "none": (0.0, 0.0),
    "50pct": (0.50, float("inf")),     # Art. 8(23A): pay > EUR 55,000, 17 years
    "25pct": (0.25, 25_000.0),         # Art. 8(21B) "returnees": income > EUR 30,000
    "20pct": (0.20, 8_550.0),          # Art. 8(21A): 7 years
}
EXEMPTION_50_MIN_PAY = 55_000.0
EXEMPTION_25_MIN_INCOME = 30_000.0


# ------------------------------------------------------------------ inputs
@dataclass
class Person:
    """One taxpayer's year. Amounts are EUR per year."""

    employment_income: float = 0.0        # gross salary incl. 13th
    self_employed_income: float = 0.0     # net self-employed profit
    rental_income: float = 0.0            # gross rents (SDC on rents abolished 2026)
    foreign_pension: float = 0.0
    other_gesy_income: float = 0.0        # other income subject to GeSY at 2.65%

    children: int = 0                     # dependants THIS parent claims
    single_parent: bool = False           # doubles the child amounts
    housing_paid: float = 0.0             # mortgage interest + rent actually paid
    green_paid: float = 0.0               # energy upgrades / EV / charger, net of grants
    home_insurance_paid: float = 0.0
    life_insurance_paid: float = 0.0      # life/provident/pension contributions

    family_gross_income: float | None = None  # for the Art. 14B limit; None = own gross
    living_alone: bool = False

    expat_exemption: str = "none"         # none | 50pct | 25pct | 20pct


@dataclass
class Result:
    gross: float
    sic: float
    gesy: float
    exempt: float
    deduction_children: float
    deduction_housing: float
    deduction_green: float
    deduction_home_insurance: float
    deduction_insurances: float            # SIC + GeSY + life (after 1/5 cap)
    taxable: float
    tax_bands: float                       # PIT from the bands
    tax_pension_flat: float                # foreign pension flat 5%, if elected
    pension_flat_elected: bool
    total_tax: float
    net: float
    warnings: list[str] = field(default_factory=list)

    @property
    def total_burden_rate(self) -> float:
        return (self.sic + self.gesy + self.total_tax) / self.gross if self.gross else 0.0


# ------------------------------------------------------------------ pieces
def pit_by_bands(taxable: float, brackets=BRACKETS_2026) -> float:
    tax = 0.0
    for lo, hi, rate in brackets:
        amount = max(0.0, min(taxable, hi) - lo)
        tax += amount * rate
    return tax


def child_deduction(children: int, single_parent: bool = False) -> float:
    total = sum(CHILD_STEPS[min(i, 2)] for i in range(children))
    return total * 2 if single_parent else total


def family_limit(children: int, living_alone: bool = False) -> float:
    if living_alone:
        return SINGLE_ALONE_LIMIT
    if children >= 5:
        return FAMILY_LIMIT_5P
    if children >= 3:
        return FAMILY_LIMIT_3_4
    return FAMILY_LIMIT_0_2


# ------------------------------------------------------------------ engine
def compute(p: Person) -> Result:
    warns: list[str] = []
    gross = (p.employment_income + p.self_employed_income + p.rental_income
             + p.foreign_pension + p.other_gesy_income)

    # --- contributions -------------------------------------------------
    sic = (SIC_RATE_EMPLOYEE * min(p.employment_income, SIC_CAP_ANNUAL)
           + SIC_RATE_SELF * min(p.self_employed_income, SIC_CAP_ANNUAL))
    if p.employment_income and p.self_employed_income:
        warns.append("Employee + self-employed in the same year: the SIC cap is "
                     "applied per income here; the Social Insurance Services apply "
                     "one combined cap — expect a small difference.")

    gesy_base_employee = p.employment_income
    gesy_base_self = p.self_employed_income
    gesy_base_other = p.rental_income + p.foreign_pension + p.other_gesy_income
    # one combined EUR 180,000 cap per person, filled in this order
    remaining = GESY_CAP_ANNUAL
    b1 = min(gesy_base_employee, remaining); remaining -= b1
    b2 = min(gesy_base_self, remaining); remaining -= b2
    b3 = min(gesy_base_other, remaining)
    gesy = b1 * GESY_RATE_EMPLOYEE + b2 * GESY_RATE_SELF + b3 * GESY_RATE_OTHER

    # --- expat exemption (reduces income tax only) ---------------------
    rate, cap = EXPAT_EXEMPTIONS[p.expat_exemption]
    exemptible = p.employment_income + (p.self_employed_income if p.expat_exemption == "25pct" else 0.0)
    exempt = min(exemptible * rate, cap)
    if p.expat_exemption == "50pct" and p.employment_income <= EXEMPTION_50_MIN_PAY:
        exempt = 0.0
        warns.append("50% exemption needs employment pay above EUR 55,000 — not applied.")
    if p.expat_exemption == "25pct" and exemptible <= EXEMPTION_25_MIN_INCOME:
        exempt = 0.0
        warns.append("25% returnee exemption needs Cyprus income above EUR 30,000 — not applied.")

    # --- foreign pension: flat 5% option vs normal bands ----------------
    # Elect the flat rate when it is cheaper; pension then leaves the band base.
    pension_flat = max(0.0, p.foreign_pension - FOREIGN_PENSION_ALLOWANCE) * FOREIGN_PENSION_FLAT_RATE

    # --- Art. 14B deductions with the hard income cliff ------------------
    fam_income = p.family_gross_income if p.family_gross_income is not None else gross
    limit = family_limit(p.children, p.living_alone)
    d_children = child_deduction(p.children, p.single_parent)
    d_housing = min(p.housing_paid, HOUSING_CAP)
    d_green = min(p.green_paid, GREEN_CAP)
    if fam_income > limit:
        if d_children or d_housing or d_green:
            warns.append(f"Family income EUR {fam_income:,.0f} exceeds the EUR {limit:,.0f} "
                         "limit — child/housing/green deductions lost (hard cut-off).")
        d_children = d_housing = d_green = 0.0
    d_home_ins = min(p.home_insurance_paid, HOME_INSURANCE_CAP)  # no income limit

    # --- assemble taxable income ----------------------------------------
    def taxable_for(include_pension_in_bands: bool) -> tuple[float, float]:
        base = gross - exempt - (0.0 if include_pension_in_bands else p.foreign_pension)
        chargeable = max(0.0, base - d_children - d_housing - d_green - d_home_ins)
        ins_cap = chargeable * INSURANCE_CAP_FRACTION
        d_ins = sic + gesy + p.life_insurance_paid
        d_ins = max(sic + gesy, min(d_ins, ins_cap)) if d_ins > ins_cap else d_ins
        taxable = max(0.0, chargeable - d_ins)
        return taxable, d_ins

    taxable_with, d_ins_with = taxable_for(True)       # pension taxed in bands
    taxable_flat, d_ins_flat = taxable_for(False)      # pension taxed flat

    tax_if_bands = pit_by_bands(taxable_with)
    tax_if_flat = pit_by_bands(taxable_flat) + pension_flat

    if p.foreign_pension > 0 and tax_if_flat < tax_if_bands:
        elected, taxable, d_ins = True, taxable_flat, d_ins_flat
        tax_bands, tax_pension = pit_by_bands(taxable_flat), pension_flat
        warns.append("Foreign pension: flat 5% option elected (cheaper this year).")
    else:
        elected, taxable, d_ins = False, taxable_with, d_ins_with
        tax_bands, tax_pension = tax_if_bands, 0.0

    if p.life_insurance_paid and d_ins < sic + gesy + p.life_insurance_paid:
        warns.append("Insurance deductions limited to 1/5 of chargeable income.")

    total_tax = tax_bands + tax_pension
    net = gross - sic - gesy - total_tax
    return Result(gross=gross, sic=sic, gesy=gesy, exempt=exempt,
                  deduction_children=d_children, deduction_housing=d_housing,
                  deduction_green=d_green, deduction_home_insurance=d_home_ins,
                  deduction_insurances=d_ins, taxable=taxable,
                  tax_bands=tax_bands, tax_pension_flat=tax_pension,
                  pension_flat_elected=elected, total_tax=total_tax, net=net,
                  warnings=warns)
