"""CLI for the Cyprus 2026 personal tax engine.

Examples:
    python cypertax_cli.py --salary 45000 --children 2 --housing 2000
    python cypertax_cli.py --self-employed 40000
    python cypertax_cli.py --salary 80000 --expat 50pct
"""
import argparse

from cypertax import Person, compute


def main() -> None:
    ap = argparse.ArgumentParser(description="Cyprus personal tax 2026 (not tax advice)")
    ap.add_argument("--salary", type=float, default=0, help="gross annual employment income")
    ap.add_argument("--self-employed", type=float, default=0, dest="selfemp")
    ap.add_argument("--rent-income", type=float, default=0, dest="rents")
    ap.add_argument("--foreign-pension", type=float, default=0, dest="pension")
    ap.add_argument("--children", type=int, default=0)
    ap.add_argument("--single-parent", action="store_true")
    ap.add_argument("--housing", type=float, default=0, help="mortgage interest + rent paid")
    ap.add_argument("--green", type=float, default=0)
    ap.add_argument("--home-insurance", type=float, default=0, dest="homeins")
    ap.add_argument("--life-insurance", type=float, default=0, dest="lifeins")
    ap.add_argument("--family-income", type=float, default=None, dest="famincome")
    ap.add_argument("--living-alone", action="store_true")
    ap.add_argument("--expat", choices=["none", "50pct", "25pct", "20pct"], default="none")
    a = ap.parse_args()

    r = compute(Person(
        employment_income=a.salary, self_employed_income=a.selfemp,
        rental_income=a.rents, foreign_pension=a.pension,
        children=a.children, single_parent=a.single_parent,
        housing_paid=a.housing, green_paid=a.green,
        home_insurance_paid=a.homeins, life_insurance_paid=a.lifeins,
        family_gross_income=a.famincome, living_alone=a.living_alone,
        expat_exemption=a.expat,
    ))

    rows = [
        ("Gross income", r.gross),
        ("Expat exemption", -r.exempt),
        ("Children deduction", -r.deduction_children),
        ("Housing deduction", -r.deduction_housing),
        ("Green deduction", -r.deduction_green),
        ("Home insurance deduction", -r.deduction_home_insurance),
        ("SIC+GeSY+insurance deduction", -r.deduction_insurances),
        ("Taxable income", r.taxable),
        ("Income tax (bands)", r.tax_bands),
        ("Foreign pension flat 5%", r.tax_pension_flat),
        ("Social insurance", r.sic),
        ("GeSY", r.gesy),
        ("NET per year", r.net),
        ("NET per month (/12)", r.net / 12),
    ]
    width = max(len(n) for n, _ in rows)
    for name, val in rows:
        print(f"{name:<{width}}  {val:>12,.2f} EUR")
    print(f"{'Total burden':<{width}}  {r.total_burden_rate*100:>11.2f} %")
    for w in r.warnings:
        print(f"! {w}")


if __name__ == "__main__":
    main()
