# Cyprus Crypto Tax Engine — Design

Date: 2026-12-02
Owner: Kypros
Status: awaiting approval (all open questions answered 2026-12-02)

## 1. Intent and why

Koinly prices per tax year by transaction count. At roughly 1,010 transactions in the
year, the next tier up costs more than the Cyprus tax actually due on the gains. Koinly
also produces no Cyprus report, so its output has to be hand-mapped onto Article 20E
anyway. And its export is paywalled, so the data cannot be retrieved without paying the
fee being avoided.

The source statements are already held locally. The missing piece is a calculation that
turns them into a defensible Article 20E figure, with a line-by-line schedule behind it.

This builds on existing work. `Working Folder/Trading Statement Analyzer/` already parses
Revolut (Invest and Crypto), Crypto.com App, eToro, Trading 212, Coinbase and Delta,
matches coin transfers between platforms so the receiving venue inherits original cost
basis, and has 103 automated checks against real statements. That tool stays as the
portfolio view. This is a separate tax engine beside it.

## 2. Goals

- For a given tax year, produce the Article 20E figure: net gain on crypto disposals,
  with 8% applied.
- Produce a per-disposal schedule: date, asset, quantity, matched acquisition lots with
  their dates and EUR cost, EUR proceeds, directly related fees, gain or loss.
- Produce a separate ordinary-income report for staking, earn interest, rewards and
  cashback, valued in EUR at receipt, kept out of the 8% pot.
- Surface every row the engine could not classify with confidence, in a file Kypros can
  correct in Excel and feed back for a re-run.
- Run entirely offline on his own machine. No account, no subscription, no network call at calculation
  time, no data leaving the laptop.
- Reconcile against a Koinly year already filed, as proof of correctness before the
  output is ever relied on.
- Be re-runnable each January with fresh exports and no code changes.

## 3. Non-goals

- Live portfolio tracking, charts, or current valuations. The analyzer does that.
- Exchange API sync or any network dependency.
- Ledger or on-chain ingestion. Ledger is cold storage; coins there are unrealized.
- Filing, submitting, or generating a TD1/IR1 form.
- Tax advice. The engine computes and shows its working; the accountant decides
  treatment.

## 4. Anti-goals

These make it a failure even if it runs:

- A number Kypros cannot defend line by line to the Tax Department.
- Silent assumptions. Anything the engine guessed must be visible and overridable.
- Any requirement for live internet access at the moment the numbers are produced.
- Quietly dropping rows it does not understand.

## 5. Constraints

### Cyprus Article 20E, in force 1 January 2026

- Flat 8% on net profit from crypto-asset disposals. Not CGT, not aggregated with other
  income. Non-dom status is irrelevant.
- Disposals: sale for fiat, crypto-to-crypto swap, payment for goods or services, gift
  or donation. Own-wallet transfers are not disposals.
- Profit = proceeds less acquisition cost less directly related transaction costs.
  Nothing wider is deductible.
- FIFO. Not in the statute; it is the Tax Department's stated position in its FAQ, which
  is what applies on audit.
- No rebasing at 1 January 2026. Disposals from that date are measured from original
  acquisition cost regardless of when acquired. Full history is therefore required even
  though only 2026 onward is taxed.
- Losses offset only crypto disposal gains, same tax year, same person. No carry-forward,
  no carry-back, no group relief, no offset against other income. Unused losses expire.
- Mining is carved out of 20E entirely, taxed under general rules at up to 35%.
- Staking rewards are ordinary income at receipt; the later disposal of those coins falls
  under the 8%.
- Everything evidenced in euro at the moment of execution. Records retained six years.

### Data

| Venue | File | Rows | EUR available? |
|---|---|---|---|
| Crypto.com App | `crypto_transactions_record_*.csv` | ~2,950 across two files | Yes — `Native Amount` is EUR on every row |
| Revolut Crypto | `84DBAB93-….csv` | 1,860 | Yes — prices and values in € |
| Revolut Invest | `127B8808-….csv` | 244 | EUR, but equities — out of scope |
| eToro | `etoro-account-statement-….xlsx` | 31,579 closed positions, of which 2,378 `Crypto` and 18 `Crypto Margin` | USD rates, plus eToro's own `Profit(EUR)` |
| Ledger | — | — | Excluded; custody only |

Crypto.com and Revolut carrying EUR natively is what keeps this offline — no historical
price feed is needed for those two. eToro is the exception and is handled in §6.5.

Composition matters for FIFO: of the Crypto.com rows, 1,287 are card cashback, 351
supercharger rewards, 202 earn-interest payments and 62 stake rewards. Revolut adds 324
staking rewards and 47 learn rewards. Each of those is a zero-cost or market-value
acquisition creating its own tax lot, which later disposals consume in FIFO order.

Current exports are dated July 2026 and must be replaced with full-year exports before
anything is filed.

### Other

- Runs on Kypros's own machine. Python 3 assumed present; confirmed working with pandas
  and openpyxl in the workspace.
- 2026 is the first Article 20E year, filed in 2027. No deadline pressure this month.

## 6. Design

### 6.1 Canonical ledger

Every parser emits rows in one schema, and nothing downstream knows which venue a row
came from:

```
timestamp_utc, venue, external_id, kind, asset, quantity,
counter_asset, counter_quantity, eur_value, eur_fee,
source_file, source_row, raw_description
```

`kind` is the engine's vocabulary, not the venue's: `BUY`, `SELL`, `SWAP`, `SPEND`,
`GIFT`, `REWARD_INCOME`, `INTEREST_INCOME`, `CASHBACK`, `TRANSFER_IN`, `TRANSFER_OUT`,
`MINING`, `NON_EVENT`.

### 6.2 Parsers

One module per venue, mapping that venue's vocabulary into `kind`. Crypto.com alone has
37 distinct transaction kinds in the data; the mapping table is explicit and every
unmapped kind is an error, never a silent skip.

### 6.3 Classification and the review loop

Some rows cannot be classified by rule. The engine writes `review.csv` with its proposed
classification, its confidence, and the raw row. Kypros edits the classification column
in Excel where it is wrong and re-runs; the engine reads the corrections back and
re-applies them on every future run keyed by `external_id`.

This is the review step, and it doubles as the audit trail: the file is a record of every
judgement call and who made it.

### 6.4 Transfer matching

Ported in behaviour from the analyzer, which already does this: a withdrawal from one
venue and a deposit at another — same asset, opposite direction, quantity within 10% to
allow for network fee, within four days — is one movement, not a sale and a purchase.
The sending side books no disposal; the receiving side inherits the original lots.

Coins sent to Ledger and not returned stay open at their original cost. Unmatched legs
are reported, never guessed at.

### 6.5 eToro and euro valuation

Real `Crypto` positions are rebuilt into buy and sell legs from Account Activity and fed
through the same FIFO engine as everything else, so cross-venue lots stay consistent.
eToro's own `Profit(EUR)` is not used as the gain — it is kept alongside as a
cross-check, and a divergence beyond a tolerance is flagged.

Where only a USD rate exists, conversion uses the FX rate on the row itself. If a row
has neither EUR nor a usable rate, it goes to `review.csv` rather than being estimated.

`Crypto Margin` (18 positions, €4,227 loss) is leveraged and arguably a derivative rather
than a crypto-asset disposal. It is computed into its own bucket and excluded from the
8% pot by default, with a note. See open questions.

### 6.6 FIFO engine

One global queue per asset across all venues, oldest lot consumed first. Each lot carries
acquisition timestamp, quantity, EUR cost and origin row. Every disposal records exactly
which lots it consumed — that linkage is the schedule.

Income receipts (staking, rewards, cashback) enter as lots at their EUR value at receipt,
which is simultaneously the income figure and the cost basis for the later disposal. That
avoids being taxed twice on the same value.

### 6.7 Outputs

Written to a dated folder per run:

| File | Contents |
|---|---|
| `article20e_summary.txt` | The headline: total proceeds, total cost, net gain, 8% due, with the loss ring-fence applied |
| `disposals_<year>.csv` | Line per disposal with its matched lots — the evidence |
| `income_<year>.csv` | Ordinary-income receipts by category, EUR at receipt |
| `holdings_<year>.csv` | Open lots at year start and year end, with cost |
| `review.csv` | Rows needing Kypros's judgement |
| `exceptions.csv` | Unmatched transfers, missing cost basis, FX gaps |
| `reconciliation.txt` | Engine vs Koinly for a filed year |

Interest income is reported in its own line rather than folded into rewards, because
crypto lending interest may attract SDC at 17% in Cyprus rather than sitting in the 8%
pot. The engine does not decide this; it keeps the figure separable so the accountant can.

### 6.8 Verification

- Unit tests on the FIFO engine against hand-computed cases, including partial lot
  consumption, same-day disposals and zero-cost lots.
- Conservation check: for every asset, lots in minus lots consumed equals holdings, to
  the satoshi.
- Reconciliation against a Koinly year already filed. This is the acceptance test. The
  engine is not relied on until it reproduces a number Kypros has already filed.

### 6.9 Technology

Python 3 with pandas and openpyxl, as his calls:

- Python because the arithmetic needs to be unit-tested, and 35,000 rows across five
  files is not browser work.
- pandas and openpyxl because they are already present and the eToro file is a 9.7MB
  multi-sheet xlsx.
- No database. Files in, files out, deterministic, diffable.
- No network at calculation time. FX rates come from a rate file downloaded once and
  kept beside the statements (see 9.5).

Lives in `Working Folder/Cyprus Crypto Tax Tracker/`, statements in `statements/`,
outputs in `output/<run-date>/`.

## 7. Approaches considered

**A — Add a Cyprus mode to the existing HTML analyzer.** Nothing to install, familiar,
already trusted. Rejected: the analyzer is built on weighted-average cost and on keeping
each statement in its own currency, and Article 20E needs FIFO and per-transaction EUR.
Both changes cut against its core, risking a tool that currently works, and a tax engine
is hard to test from inside a browser page.

**B — Separate Python engine, analyzer untouched. CHOSEN.** The hard part is defensible
FIFO in euro with a line-by-line schedule, not an interface. Testable, re-runnable, and
the review file gives the human judgement step without a UI to maintain.

**C — A full local Koinly: server, database, web UI, ongoing tracking.** Rejected: the
largest build and the most maintenance, to replace something being dropped on cost
grounds. For ~1,010 transactions reconciled once a year, the UI earns nothing the
accountant needs.

Kypros picked B on 2026-12-02.

## 8. Left to the builder

- Module layout and CLI shape.
- Test framework choice.
- `review.csv` column ordering and how overrides are stored.
- Exact divergence tolerance for the eToro cross-check.

## 9. Review resolutions

A fresh engineer reviewed this design without sight of the conversation. Their questions
are resolved below. Items marked **[call]** were settled by me and are open to challenge.

### 9.1 The analyzer is JavaScript, so parsers are reimplementations, not ports

The Trading Statement Analyzer is a single HTML file with inline JS. Nothing is reusable
as code. What *is* reusable, and valuable: its README documents each venue's export path
and quirks, its source encodes the venue-vocabulary mappings already worked out once, and
its transfer-matching rule is specified precisely enough to reimplement directly (same
asset, opposite direction, different venue, quantity within 10%, within four days). Its
103 checks ran against these same statement files, which become the Python fixtures.

**[call]** Plan for reimplementation effort, not porting effort, but treat the analyzer as
the specification rather than starting the analysis from scratch.

### 9.2 eToro legs are rebuildable - confirmed against the data

Account Activity carries 109,180 rows including 31,645 `Open Position` and 31,579
`Position closed` entries with units, amount, position ID and asset type. Buy and sell
legs do not need to be inferred. It also holds 23 `Staking` and 15 `AirDrop` rows, which
are income receipts the Closed Positions sheet does not show.

eToro itself distinguishes `Crypto` from `CFD` and `Crypto Margin` in its own Type
column, so the 2,378 `Crypto` positions are its non-leveraged product.

### 9.3 Missing acquisition history **[call]**

Policy, in order:

1. If an opening-balances file is supplied, use its lots.
2. Otherwise the disposal is computed at zero cost basis - the most conservative
   outcome, never the cheapest - and written to `exceptions.csv`.
3. The run does not halt, but `article20e_summary.txt` is stamped PROVISIONAL and states
   how many disposals lacked basis and what share of the gain they represent.

An `opening_balances.csv` input is added to the design: asset, quantity, acquisition date,
EUR cost, source note. It is the one place a human asserts a figure the statements do not
evidence, so every lot from it is tagged as such in the disposal schedule.

A silently wrong number is the thing section 4 forbids. A visibly provisional one is not.

### 9.4 Row identity across re-exports **[call]**

Where a venue supplies no stable ID, identity is a SHA-256 fingerprint of timestamp +
venue + kind + asset + quantity + description, plus an occurrence index to break ties
between genuinely identical rows (repeated identical cashback amounts will collide
otherwise). Corrections are stored against the fingerprint.

On each run the engine reports how many stored corrections failed to re-attach. Non-zero
is a loud warning, not a footnote - a correction that silently stops applying is exactly
the failure mode section 4 forbids.

### 9.5 FX source **[call]**

The "no network, ever" wording was too strong and conflicted with computing eToro at all.
Resolved: a single ECB daily-rate file, downloaded once and stored beside the statements,
is the sole USD/EUR source. Calculation remains fully offline.

One source for the whole dataset, consistently applied, is more defensible than mixing
eToro's per-row rate with a central-bank rate depending on what each row happens to carry.
eToro's own rate is retained in the output as a cross-check column, not used as the basis.

### 9.6 Milestones **[call]**

- **Now:** engine, tests, and a dry run over the July 2026 exports. Output marked
  PROVISIONAL, since the year is incomplete.
- **January 2027:** fresh full-year exports, final run, accountant review.

Acceptance of the *engine* happens now, via tests and reconciliation. Acceptance of the
*filing figure* waits for complete data.

## 10. Open questions for Kypros

Each changes what gets built. Answers go into this document before the plan is written.

**Q1 - Reconciliation.** Which Koinly year can we check against, what do you still hold
for it (a downloaded report, or only on-screen totals), and did Koinly have all four
venues loaded? If Koinly never saw eToro, reconciling proves nothing about the hardest
parser, and we need a different acceptance gate. Note also that any filed year predates
Article 20E, so Koinly may have been on a different cost-basis method entirely.

**Q2 - eToro margin.** The 18 `Crypto Margin` positions (EUR 4,227 loss) are leveraged and
arguably derivatives outside 20E. Default is to exclude them from the 8% pot and report
separately. Confirm, or say they go in.

**Q3 - Cashback and rewards treatment.** Per category, each is either income at market
value with that value as basis, or a rebate at zero basis. The two move the 8% figure in
opposite directions across roughly 2,640 rows. My defaults: staking and earn interest as
income; card cashback as a rebate at zero basis; supercharger and learn rewards as income.
Is an accountant engaged who should set these instead?

**Q4 - GoMining.** Mining sits outside 20E at up to 35%, and the engine has a `MINING`
category with no venue behind it. In scope? If so, what export exists? If not, the
category is documented as deliberately unreachable.

**Q5 - Where this lives.** The Working Folder is Google Drive-synced, so statements and
outputs would sync to Google. If that is not what you want for this data, name a local
path and the project goes there instead.

## 11. Answers (2026-12-02)

**Q1 - Reconciliation. Answered, and it changes the acceptance gate.**

Read directly from the Koinly portfolio on 2026-12-02:

- Settings: base currency EUR, home country Cyprus, tax year 1 Jan - 31 Dec, timezone
  Asia/Nicosia (EET), cost basis **FIFO**, wallet-based cost tracking **off** (universal).
  Koinly displays "Koinly hasn't verified the tax rules for Cyprus".
- Toggles ON: airdrops, forks, mining and rewards as income; realize gains on
  crypto-to-crypto; realize gains on liquidity; realize gains on transfer fees; transfer
  fees as deductible costs; trading fees as disposal costs.
- Toggles OFF: treat other gains as capital gains; treat cashbacks and fee refunds as
  zero-cost deposits (so cashbacks currently count as income at market value).
- 2026 tax year: 1,523 transactions. Capital gains EUR 734. Other gains EUR 0.
  Income EUR 62. Costs EUR 0. Gifts/donations/lost EUR 0. Gains concentrated in
  January (EUR 692); March is -EUR 2.

**The wallets Koinly actually holds are only three:** Crypto.com App (1,921 transactions,
last imported about a year ago), Ledger (1 account, 32 transactions, synced 3 months ago),
Revolut (2,486 transactions, synced within the hour). **eToro is absent entirely.**

Consequences:

1. Koinly's EUR 734 is not the 2026 Article 20E figure. It omits eToro completely and
   omits roughly a year of Crypto.com activity (1,921 rows in Koinly against ~2,950 in
   the local exports). The real figure will differ, probably upward.
2. Reconciling against it therefore validates the **engine**, not the **number** - and
   says nothing at all about the eToro parser, which is the largest and hardest one.

**[call] Revised acceptance gate**, replacing the single test in section 6.8:

- **Gate A - engine parity.** Run the engine over exactly the three wallets Koinly holds,
  with its toggle settings mirrored (notably cashbacks as income, not zero-cost), and
  reproduce EUR 734 capital gains and EUR 62 income. Both are universal FIFO in EUR, so
  this is a like-for-like test of the lot engine.
- **Gate B - eToro, separately.** No external figure exists to check against, so: unit
  tests over hand-computed cases, the conservation check, and a per-position comparison
  against eToro's own `Profit(EUR)` column with divergences listed rather than averaged.
- **Gate C - completeness.** Every input row is accounted for as processed, classified,
  excluded with a reason, or in `exceptions.csv`. No row is silently dropped.

Gate A is the one that proves the arithmetic. Gate C is the one that catches the failure
mode that actually bit here: data that was simply never loaded.

**Q2 - eToro margin.** Confirmed. The 18 `Crypto Margin` positions are excluded from the
8% pot and reported in their own bucket.

**Q3 - Cashback and rewards. No decision yet; the Tax Department's guidance is expected
early 2027 and nobody will commit before then.** So treatment becomes configuration, not
a hard-coded default:

- `policy.toml` holds one setting per category: staking, earn interest, supercharger
  rewards, learn rewards, card cashback, airdrops. Each is `income_at_market`,
  `rebate_zero_basis`, or `not_income_market_basis`.
- The engine additionally emits `sensitivity.csv`: the Article 20E figure, the ordinary
  income figure and the 8% due under each policy combination, so the accountant can be
  handed one page showing what each choice costs rather than an abstract question.
- Shipped defaults mirror Koinly's current configuration, so Gate A stays meaningful.
  They are defaults, not recommendations.

**Q4 - GoMining. Out of scope.** Mining is revenue rather than trading profit and is
handled separately outside this engine. The `MINING` category is retained in the
vocabulary only so that a mining row appearing in a venue export is classified and
excluded explicitly, never silently swept into the 8% pot.

**Q5 - Location.** Google Drive, as now. Project stays in
`Working Folder/Cyprus Crypto Tax Tracker/`.

## 12. Scope revision (2026-12-02, after Q1 follow-up)

Facts established: Crypto.com dormant for over a year; Revolut the only venue transacted
on since mid-2025; eToro positions **sold for cash** in 2024-25, with fiat withdrawn and
used to buy afresh on Revolut; some losing eToro positions still held, unsold.

### 12.1 eToro leaves v1

Selling for cash in 2024-25 means those disposals happened before Article 20E existed,
under the previous regime, and nothing but money crossed to Revolut. The Revolut lots
begin with fresh fiat purchases, so no eToro acquisition cost is load-bearing for a 2026
disposal.

What remains on eToro is unsold and therefore unrealized. No 20E event until it is sold.

**Removed from v1:** the eToro parser, the Account Activity leg reconstruction, the
`Profit(EUR)` cross-check, the `Crypto Margin` bucket, and Gate B.

**Recorded as a known gap:** before any of the remaining eToro positions is sold, the
eToro parser must exist, or those disposals will have no cost basis. This is written into
the summary output as a standing note so it cannot be forgotten in a later year.

Q2 is moot for v1.

### 12.2 The FX component disappears with it

eToro was the only USD source. Revolut Crypto prices in EUR, Crypto.com carries
`Native Amount` in EUR, and Ledger holds no priced events at all.

**Removed:** the ECB rate file, the rate-table loader, and the per-row FX fallback of
section 9.5. The anti-goal reverts to its original and now accurate form: **no network,
ever.** Not at calculation time, not at setup. Nothing in v1 needs it.

### 12.3 Venue set for v1

| Venue | Role | Data |
|---|---|---|
| Revolut Crypto | Primary. All 2026 disposals and income. | 1,860 rows, EUR throughout |
| Crypto.com App | Cost-basis lineage only. Dormant since 2025; coins moved out to Revolut. | ~2,950 rows, EUR via `Native Amount` |
| Ledger | Custody. Transfers out and back, carrying basis. No disposals. | Transfer legs only |

Full history still required from both active sources: there is no rebasing at
1 January 2026, so a 2026 disposal of a coin bought on Crypto.com in 2021 is measured
from that 2021 cost.

### 12.4 Acceptance gates, final

- **Gate A - parity.** Engine over these three wallets with Koinly's toggles mirrored,
  reproducing capital gains EUR 734 and income EUR 62 for 2026. Since 2026 activity is
  effectively Revolut-only and Revolut is synced current, this is now close to a check of
  the real filing figure rather than only of the arithmetic.
- **Gate C - completeness.** Every input row processed, classified, excluded with a
  stated reason, or in `exceptions.csv`. Nothing silently dropped.

Gate B is withdrawn with the eToro parser.

### 12.5 Effect on the build

Roughly half the work removed, and the half carrying the least certain data: a 9.7MB
five-sheet workbook with 109,180 activity rows and 31,579 closed positions, the
derivative-versus-asset judgement, and the FX chain. What remains is three CSV parsers
over clean EUR data, the FIFO engine, the review loop, and the reports.
