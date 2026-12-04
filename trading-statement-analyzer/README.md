# Trading Statement Analyzer

Open `trading-statement-analyzer.html` in any browser (double-click it). Drag your statement exports onto the page — everything is processed locally, nothing leaves your computer.

**Your data is remembered** (Dec 2026): statements you drop in are saved in the browser's local storage (IndexedDB) on your own computer, so reopening the page brings everything back — no re-importing. Re-dropping a file with the same name replaces the old version, each file row has a "remove" button, and "Remove all files & clear saved data" wipes everything. Note: the saved data belongs to the browser profile and the file's location — if you move the HTML file or switch browsers, you'll need to drop the statements in again.

**Overlapping statements are safe to load together** (updated Dec 2026): if the same transaction appears in more than one file (e.g. a full-history eToro export plus a 2025-only one, or two Revolut exports of the same period), it is counted once — each file row shows how many duplicates of earlier files were ignored. Load your most complete file first for the cleanest attribution.

**Also supported since Dec 2026:** Ledger Live CSV exports and on-chain XRP Ledger wallet exports (timestamp/direction/asset/quantity) — their IN/OUT movements join the wallet-transfer matching, so coins sent to your hardware/on-chain wallet keep their cost basis. **Wealthyhood** offers PDF-only statements (no CSV), so it can't be dropped in directly yet — when you have your first statement, it can be converted and support added.

## What it shows

**Account overview (per currency, never mixed):** deposits, withdrawals, net deposited, realized P&L, fees, spreads, total buys, total sells, dividends, interest/rewards. The platform chips at the top filter everything — pick Crypto.com and the overview, transfers and instrument table show only Crypto.com; pick All platforms for the combined view.

**★ ALL COMBINED · EUR row:** an extra overview section converts every currency bucket to EUR and sums them. Rates are fetched automatically (ECB reference rates via frankfurter.dev, needs internet) and shown in an editable FX bar — you can type your own rates any time, e.g. when offline.

**Hiding clutter:** each currency section has a "· hide" link (e.g. to hide a GBP bucket with one tiny transaction) — hidden currencies are excluded from the combined EUR row too, and can be restored from the "Hidden currencies" line. The Wallet Transfers table has a Hide/Show details button; even when collapsed you keep the summary line showing the net value of coins sitting in external / not-yet-loaded wallets (sent out minus received back, at market value on the transfer date, with the cost basis of those coins alongside). Both preferences are remembered between sessions.

**Per instrument:** number of buys/sells, buy quantity, average/lowest/highest buy price, total bought, average/lowest/highest sell price, total sold, current holding quantity, average cost of holdings, realized P&L, fees, spread. Table is sortable (click headers), searchable, filterable by platform, and exportable to CSV.

**Wallet transfers traced across platforms:** when you withdraw crypto from one platform and deposit it to another (e.g. XRP from Crypto.com to Revolut), the two legs are matched automatically — same coin, opposite direction on different platforms, received quantity within 10% of sent (network fee), within 4 days. The sending platform books **no loss**, and the receiving platform inherits the **original cost basis** instead of the market value on the day of transfer. The Wallet Transfers table shows every matched pair, the network fee in coin units, the cost carried, and flags unmatched legs (usually meaning the other side's statement isn't loaded).

## How to export statements from each platform

| Platform | Where to export | Format |
|---|---|---|
| Trading 212 | App/Web → Settings icon → History → Export (choose date range, include all types) | CSV |
| eToro | Web → Portfolio → clock icon (History) → Settings gear → Account Statement → choose dates → download Excel | XLSX |
| Revolut (Invest) | App → Invest → ... → Statements → Account statement → Excel/CSV | CSV |
| Revolut (Crypto) | App → Crypto → ... → Statements (both the old Product/Fiat-amount and the new Symbol/Quantity/Price/Value layouts are supported) | CSV |
| Crypto.com App | App → Accounts → Transaction History → Export (choose "Crypto Wallet", full date range) | CSV |
| Coinbase | Web → Profile → Statements / Reports → Generate report → Transaction history | CSV |
| Delta | App → Settings → Export transactions (Pro feature) | CSV |

Load as many files as you like at once — each platform gets its own section and filter chip.

## Notes & assumptions

- **Realized P&L**: uses the platform's own figure when the statement provides one (Trading 212 "Result", eToro "Profit"). Otherwise it is computed with the weighted-average-cost method from your buys/sells in the file. If a statement doesn't cover your full history, computed P&L and average cost will only reflect the period exported — export the full date range for accurate numbers.
- **Avg Cost (holdings)**: weighted-average cost of units still held after all sells in the file.
- **Coinbase** reports "Fees and/or Spread" as one combined number — it's counted under Fees.
- **eToro** spreads come from the Closed Positions sheet; positions still open are picked up from Account Activity.
- **Crypto transfers** (send/receive/wallet withdrawals) are never treated as sales or purchases. Matched pairs carry cost basis across platforms; an unmatched incoming transfer falls back to the value shown on the statement until you load the sending platform's statement.
- If a transfer crosses statements in different currencies (e.g. a EUR-based and a USD-based statement), the cost is carried as-is and flagged in the Wallet Transfers table — no FX conversion is applied.
- Values stay in each statement's own currency; totals are grouped per currency and never converted or mixed.

*Built 2026-07-16 with Claude. Tested against sample statements for all eight supported formats including cross-wallet transfer tracing (103 automated checks).*
