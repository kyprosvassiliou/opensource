# opensource

Tools I built when filing my own taxes — shared in case they save you the same money they saved me.

## Why these exist

When I sat down to file my tax report, I was a few transactions over the pricing tier of the crypto tax service I was using. Crossing that limit meant the report would have cost me about **4× the tax I actually owed** — and it didn't even produce a report for my country. So instead of paying, I built the tools myself. Everything here runs **locally on your own machine**: your statements never leave your computer.

## What's inside

### `trading-statement-analyzer/`

A single-file HTML dashboard — open it in a browser, drag in statement exports, and see what your trading actually looks like across platforms:

- Supported exports: **Trading 212, eToro (XLSX account statement), Revolut Invest & Crypto (old and new layouts), Crypto.com App, Coinbase, Delta, Ledger Live, XRP Ledger wallet** — auto-detected.
- Per currency: deposits, withdrawals, net deposited, realized P&L, fees, spreads, buys/sells, dividends, interest — plus a combined row converted to EUR (editable ECB rates).
- Per instrument: avg/low/high buy and sell prices, holdings, weighted-average cost, realized P&L.
- **Wallet transfers traced across platforms**: a withdrawal on one platform matched to the deposit on another carries the *original cost basis* — no phantom losses on the sending side, no reset cost on the receiving side.
- **Overlapping statements deduplicated**: load a full-history export next to a partial one and every transaction counts once.
- Statements are remembered between sessions (browser IndexedDB, local only).

No install, no server, no accounts. Open `trading-statement-analyzer.html` and drop files on it. See its own README for export instructions per platform and the calculation assumptions.

### `cytax/`

A Python engine that computes the **Cyprus Article 20E** figure (flat 8% on crypto disposal gains, in force since 1 January 2026) from exchange exports, fully offline — there's even a test that fails if the package ever makes a network call.

- FIFO, universal cost tracking, EUR, calendar year in Nicosia local time; losses ring-fenced to same-year crypto gains.
- Parsers for Revolut crypto, Crypto.com App, and XRP Ledger accounts; a completeness gate refuses to produce numbers if any input row is unaccounted for.
- Ambiguous treatments (staking rewards, cashback…) are **configuration** (`policy.toml`), not silent assumptions — `sensitivity.csv` shows what each choice costs, for the conversation with your accountant.
- Outputs a full evidence trail: per-disposal lots, income by category, open holdings, exceptions, and a review loop for rows that need human judgement.

```
python -m cytax.cli --statements statements --year 2026 --outdir output/2026
```

See `cytax/README.md` for details and current status (outputs are stamped PROVISIONAL until parity validation passes — see `cytax/docs/gate-a-result.md`).

## Notes for this public release

- Personal data files (my own ledgers, reward valuations and statement-derived fixtures) were removed before publishing. Two test fixtures (`revolut_crypto_sample.csv`, `cryptocom_sample.csv`) are therefore absent — `test_parser_revolut.py` and `test_parser_cryptocom.py` expect you to supply equivalent samples from your own exports.
- **None of this is tax advice.** The tools compute and show their working; treatment decisions belong to you and your accountant.

## License

MIT — see [LICENSE](LICENSE).
