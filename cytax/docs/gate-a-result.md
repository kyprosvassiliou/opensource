# Gate A result — Koinly parity, tax year 2026

Measured 2026-12-02. **Gate A is not passed.** It cannot be passed with the data
currently available, and the tolerance has not been widened to make it appear so.

## Reference figures

Read from the Koinly portfolio on 2026-12-02, tax year 2026 (1,523 transactions):

| Figure | Koinly |
|---|---|
| Capital gains | EUR 734 |
| Other gains (futures, derivatives) | EUR 0 |
| Income | EUR 62 |
| Costs and expenses | EUR 0 |

Koinly settings, mirrored in `policy.toml`: EUR, Cyprus, FIFO, universal cost
tracking, 1 Jan – 31 Dec, Asia/Nicosia. Income toggles on; "treat other gains as
capital gains" and "treat cashbacks as zero-cost deposits" both off. Koinly
displays "Koinly hasn't verified the tax rules for Cyprus".

## Engine figures

Run over `reference/statements` (Revolut Crypto and two Crypto.com exports, all
dated 16 July 2026):

| Figure | Engine | Koinly | Divergence |
|---|---|---|---|
| Capital gains | EUR 615.52 | EUR 734 | −118.48 |
| Income | EUR 0.00 | EUR 62 | −62.00 |
| Rows unaccounted for | 0 | — | gate passed |

4,812 rows read, 4,399 processed, 258 excluded as non-events, 155 in exceptions,
0 duplicates, 0 unaccounted.

## Why they differ

Four causes, none of which is an arithmetic fault in the engine:

1. **Data vintage.** The reference exports end 16 July 2026. Koinly's Revolut
   wallet was synced within the hour on 2 December. Roughly four and a half
   months of disposals are simply absent from the engine's input.
2. **Ledger is missing.** Koinly holds a Ledger account with 32 transactions.
   No Ledger export exists yet, so those transfer legs cannot be matched —
   89 outgoing and 45 incoming legs are currently unmatched.
3. **Revolut does not price its rewards.** All 371 staking and learn reward
   rows arrive with the Price, Value and Fees columns empty. Koinly values them
   from its own market data, which is where its EUR 62 of income comes from.
   An offline engine has no such source: those rows are flagged `MISSING_VALUE`
   and excluded from income rather than valued at zero.
4. **Different Crypto.com corpora.** Koinly holds 1,921 Crypto.com transactions
   from an import about a year old. The local export holds roughly 2,950. The
   two are not the same dataset.

A further 66 rows are `UNCLASSIFIED` pending review decisions, and 17 disposals
have no acquisition lot.

## What closing the gate requires

1. Fresh full-year exports of all three wallets, Ledger included, taken on the
   same day the Koinly figures are read.
2. `review.csv` completed for the 66 unclassified rows.
3. A decision on reward valuation (cause 3). Either supply euro values through
   `review.csv`, accept that income is understated and say so on the return, or
   add a local price table — which would end the engine's fully-offline property
   and should be a deliberate choice, not a default.

Run it with:

```
CYTAX_GATE_STATEMENTS=<path to the full export set> pytest -m gate
```

Until it passes, every figure this engine produces is marked PROVISIONAL.
