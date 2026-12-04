# Cyprus Personal Tax 2026

Gross-to-net calculators for Cyprus **tax year 2026** — the first year of the tax reform (Law Ν.244(Ι)/2025, in force 1 January 2026). Two versions:

- **`cyprus-tax-2026.html`** — open in any browser. Quick gross-to-net for employees and the self-employed with the new deductions. Nothing leaves your machine.
- **`python/`** — the advanced engine (`cypertax.py`), a CLI (`cypertax_cli.py`) and a test suite. Handles multiple income types in one year (salary, self-employed, rents, foreign pension), the foreign-pension flat-5% election, expat exemptions, and the combined GeSY cap.

```
python python/cypertax_cli.py --salary 45000 --children 2 --housing 2000
python python/test_cypertax.py        # or: pytest -q
```

## The 2026 rules implemented

| Rule | Value |
|---|---|
| Income tax brackets | €0–22,000 @ 0% · –32,000 @ 20% · –42,000 @ 25% · –72,000 @ 30% · above @ 35% |
| Social insurance | employee 8.8%, self-employed 16.6%, on insurable earnings capped at €68,904/yr |
| GeSY | employee 2.65%, self-employed 4%, other income 2.65%, one combined cap at €180,000 |
| Child deduction (per parent) | €1,000 / €1,250 / €1,500 (3rd+), doubled for single parents |
| Housing | up to €2,000/person, mortgage interest **and** rent combined |
| Green / energy | up to €1,000/person (grants reduce the base) |
| Home insurance vs disasters | up to €500, **no income limit** |
| Deduction income limits | hard cut-offs: €100k (0–2 children), €150k (3–4), €200k (5+), €40k single living alone |
| Insurance deductions | SIC + GeSY + life/provident capped at 1/5 of chargeable income |
| Expat exemptions | 50% Art. 8(23A) (pay > €55k) · 25% returnees Art. 8(21B) (max €25k) · 20% Art. 8(21A) (max €8,550) |
| Foreign pension | optional flat 5% above €5,000 — the engine elects whichever is cheaper each year |

## Simplifications (read before relying on it)

- Self-employed SIC uses your declared income; the statutory **minimum insurable amounts per occupation category** are not modelled.
- Green-deduction **4-year carry-forward** is not modelled (single-year view).
- Employee + self-employed in the same year: the SIC cap is applied per income type; the Social Insurance Services apply one combined cap.
- The 50% expat exemption's behaviour on changing employer is disputed between Tax Department publications — the tools don't model employer changes.
- Monthly net is annual ÷ 12; payroll withholding timing, Τ.Φ.59 employer claims and the 13th-salary month split are not simulated.

Sources: Ν.244(Ι)/2025 (cylaw.org), Cyprus Tax Department reform FAQ 11.05.2026 (gov.cy), PwC Cyprus Tax Summaries 2026, KPMG Cyprus 2026 insurable earnings alert.

**Not tax advice.** The tools show their working; your accountant decides.
