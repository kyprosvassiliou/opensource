# opensource

Tools I built for myself — shared in case they save you the same money and time they saved me.

## Why this repo exists

When I sat down to file my tax report, I was a few transactions over the pricing tier of the crypto tax service I was using. Crossing that limit meant the report would have cost me about **4× the tax I actually owed** — and it didn't even produce a report for my country. So instead of paying, I built the tools myself, and I keep adding tools here as I need them.

The first tools happen to be about trading and taxes, but this repo isn't limited to that — anything I build that solves a real problem will land here. Whatever the topic, every tool will be **useful one way or another**, and all follow the same principles: **runs locally on your own machine, no accounts, no servers, your data never leaves your computer.**

## The tools

| Tool | What it does | Stack |
|---|---|---|
| [trading-statement-analyzer](trading-statement-analyzer/) | Drag-and-drop dashboard for statement exports from Trading 212, eToro, Revolut, Crypto.com, Coinbase, Delta, Ledger Live and XRP Ledger. Real P&L, fees, spreads, avg buy/sell prices per instrument, cross-platform wallet-transfer tracing with cost basis carried, duplicate-safe overlapping statements, combined EUR totals. | Single HTML file |
| [cytax](cytax/) | Cyprus **Article 20E** crypto tax engine (flat 8% on disposal gains, from 1 Jan 2026). FIFO, EUR, completeness gate, full evidence trail, policy-driven treatment of ambiguous income with sensitivity analysis. Offline by test-enforced guarantee. | Python |
| [cyprus-personal-tax](cyprus-personal-tax/) | Cyprus **personal income tax 2026** (the tax-reform year): new brackets (€22,000 tax-free), SIC & GeSY, the Art. 14Β family deductions with their hard income limits, expat exemptions, foreign-pension flat-5% election. Simple browser calculator + advanced Python engine with tests. | HTML + Python |

Each tool is self-contained in its own folder with its own README covering usage, assumptions and limitations. Start there.

## Repo conventions

- One folder per tool; no shared code between tools.
- Every tool ships with its README and, where applicable, its tests.
- No personal data: statements, ledgers and real-transaction fixtures stay out of the repo. Two cytax parser tests (`test_parser_revolut.py`, `test_parser_cryptocom.py`) therefore expect you to supply sample files from your own exports.

## Disclaimer

**None of this is tax or financial advice.** The tools compute and show their working; decisions belong to you and your accountant.

## License

MIT — see [LICENSE](LICENSE). Applies to every tool in this repo.
