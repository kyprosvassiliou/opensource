# Cyprus Crypto Tax Tracker

Computes the Cyprus **Article 20E** figure (flat 8% on crypto disposal gains,
in force from 1 January 2026) from your own exchange exports, offline.

Built because Koinly's tier pricing exceeded the tax due, and because Koinly
produces no Cyprus report.

## Running it

```
python -m cytax.cli --statements statements --year 2026 --outdir output/2026
```

Put the exports in `statements/`. Nothing leaves the machine; the package
makes no network calls of any kind (there is a test that enforces this).

Useful flags:

| Flag | What it does |
|---|---|
| `--review review.csv` | re-apply your corrections from a previous run |
| `--opening-balances f.csv` | supply lots the statements cannot evidence |
| `--transfer-window-days N` | how long a round trip to Ledger may take (default 120) |
| `--final` | drop the PROVISIONAL stamp on a complete, clean year |

Exit codes: `0` clean, `1` parse or configuration error, `2` the completeness
gate failed — a file in `statements/` that no parser recognised, or rows that
could not be accounted for.

## What it produces

| File | What it is |
|---|---|
| `article20e_summary.txt` | the headline: net gain, 8% due, income, warnings |
| `disposals_<year>.csv` | one row per disposal with the lots behind it — the evidence |
| `income_<year>.csv` | staking, interest, rewards, cashback, by category |
| `holdings_<year>.csv` | open lots with cost |
| `exceptions.csv` | anything the engine would not decide silently |
| `sensitivity.csv` | the figure under each treatment policy |
| `review.csv` | rows needing your judgement; correct and re-run |
| `completeness.txt` | every input row accounted for |

## The rules it implements

Flat 8%, FIFO, universal cost tracking, euro, calendar year in Nicosia local
time. Losses offset only crypto disposal gains of the same year and expire.
Mining sits outside Article 20E. No rebasing at 1 January 2026 — a disposal is
measured from original acquisition cost whenever the coins were bought.

FIFO is not in the statute; it is the Tax Department's stated position.

## What it does not do

- **eToro.** Out of scope: those positions were sold for cash in 2024-25,
  before Article 20E. Positions still held there are unrealised. **Before
  selling any of them, an eToro parser must exist** or the disposal has no
  cost basis.
- **Price anything.** Revolut leaves the Value column empty on staking and
  learn rewards. Those rows are flagged, not valued at zero and not guessed.
- **Give tax advice.** It computes and shows its working. Your accountant
  decides treatment; `sensitivity.csv` is for that conversation.

## Status

Gate A (parity against Koinly) is **not passed** — see `docs/gate-a-result.md`
for the four reasons and what closing it requires. Until then every output is
stamped PROVISIONAL.

Tests: `python -m pytest -q`
