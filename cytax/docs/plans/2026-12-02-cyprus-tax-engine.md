# Cyprus Article 20E Tax Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a defensible Cyprus Article 20E figure for a tax year from local exchange exports, with a per-disposal schedule behind it.

**Architecture:** Parsers normalise each venue export into one canonical euro ledger; a classification layer applies configurable policy and routes uncertain rows to a human review file; external-wallet transfers move lots into suspense rather than disposing them; a universal FIFO engine consumes lots across all venues; aggregation splits the result into the 8% pot and ordinary income, applies the same-year loss ring-fence, and writes CSV reports plus a sensitivity matrix.

**Tech Stack:** Python 3.10+, stdlib `decimal`/`csv`/`hashlib`/`tomllib`, pandas + openpyxl (reading only), pytest.

**Spec:** `../../2026-12-02-cyprus-crypto-tax-engine-design.md`

## Global Constraints

- Python 3.10 or later. `tomllib` is stdlib from 3.11; on 3.10 fall back to `tomli`.
- **No network access anywhere in the package.** No `requests`, `urllib`, `httpx`, or socket use. A test asserts this.
- All monetary and quantity arithmetic uses `decimal.Decimal`. Never `float`. Quantities to 18 dp, euro amounts rounded to 2 dp only at report time.
- Base currency EUR. Cost basis method FIFO. Cost tracking universal (one lot queue per asset across all venues).
- Tax year is the calendar year, 1 January to 31 December. Timezone `Europe/Nicosia` (EET/EEST) for deciding which year a transaction falls in; timestamps stored as UTC.
- Losses offset only crypto disposal gains, same tax year, same person. No carry-forward, no carry-back, no offset against other income. Unused losses expire.
- Mining is outside Article 20E. A `MINING` row is classified and excluded explicitly, never swept into the 8% pot.
- Article 20E applies to disposals from 2026-01-01 regardless of acquisition date. No rebasing.
- Tax rate constant: `ARTICLE_20E_RATE = Decimal("0.08")`.
- Every output file carries a `PROVISIONAL` stamp unless the run is explicitly marked final.

## Review Focus

Input classes the spec implies but no feature task would otherwise exercise. Each has a test pinned to the task that owns the code.

1. **Byte-identical duplicate exports in `statements/`** — the Drive folder already holds two Revolut CSVs of identical size under different names. Must be deduplicated to one logical transaction set, not double-counted. *(Task 4)*
2. **Overlapping date-range exports from one venue** — a full-history export plus a year-scoped export of the same venue. Overlapping rows must collapse to one, non-overlapping rows must all survive. *(Task 4)*
3. **Header-only or empty export file** — the Drive folder holds a 165-byte Crypto.com CSV. Must be recognised as a valid empty export, not a parse failure and not a silent skip. *(Task 4)*
4. **Disposal with no acquisition lot** — must produce a zero-basis disposal, an `exceptions.csv` entry and a PROVISIONAL stamp, never a crash, a negative quantity, or a silently dropped row. *(Task 7)*
5. **Send and receive legs at the same venue** — coins leaving to Ledger and returning months later to the same venue must match through suspense and book no disposal. The naive different-venue rule would book a phantom gain on the way out and a zero-basis lot on the way back. *(Task 6)*

---

## File Structure

| Path | Responsibility |
|---|---|
| `src/cytax/models.py` | `Kind` enum, `Tx`, `Lot`, `Disposal`, `IncomeItem` dataclasses |
| `src/cytax/fingerprint.py` | Stable row identity across re-exports |
| `src/cytax/parsers/revolut_crypto.py` | Revolut Crypto CSV to `Tx` |
| `src/cytax/parsers/cryptocom_app.py` | Crypto.com App CSV to `Tx` |
| `src/cytax/parsers/__init__.py` | Format detection and parser registry |
| `src/cytax/ingest.py` | Directory load, dedupe, canonical ledger, row accounting |
| `src/cytax/policy.py` | `policy.toml` load, category to treatment mapping |
| `src/cytax/classify.py` | Policy application, `review.csv` round-trip |
| `src/cytax/transfers.py` | External-wallet suspense matching |
| `src/cytax/fifo.py` | Lot queue, disposal matching |
| `src/cytax/tax.py` | Year aggregation, ring-fence, income split |
| `src/cytax/sensitivity.py` | Policy-combination matrix |
| `src/cytax/reports.py` | All output writers |
| `src/cytax/cli.py` | Entry point |
| `tests/` | One test module per source module, fixtures under `tests/fixtures/` |

---

### Task 1: Models, fingerprint and the no-network guard

**Files:**
- Create: `src/cytax/__init__.py`, `src/cytax/models.py`, `src/cytax/fingerprint.py`, `pyproject.toml`
- Test: `tests/test_models.py`, `tests/test_fingerprint.py`, `tests/test_no_network.py`

**Interfaces:**
- Produces: `Kind` (StrEnum: `BUY`, `SELL`, `SWAP`, `SPEND`, `GIFT`, `REWARD`, `INTEREST`, `CASHBACK`, `AIRDROP`, `TRANSFER_IN`, `TRANSFER_OUT`, `MINING`, `NON_EVENT`, `UNKNOWN`); `Tx(timestamp_utc: datetime, venue: str, kind: Kind, asset: str, quantity: Decimal, counter_asset: str | None, counter_quantity: Decimal | None, eur_value: Decimal | None, eur_fee: Decimal, source_file: str, source_row: int, raw_description: str, external_id: str | None, fingerprint: str)`; `Lot(acquired_utc, asset, quantity, eur_cost, origin_fingerprint, asserted: bool)`; `Disposal(timestamp_utc, asset, quantity, eur_proceeds, eur_fee, matched: list[tuple[Lot, Decimal]], eur_cost, gain)`; `IncomeItem(timestamp_utc, category, asset, quantity, eur_value, fingerprint)`; `fingerprint(tx_fields: dict, occurrence: int) -> str`

- [ ] **Step 1: Write the failing tests**

```python
def test_fingerprint_is_stable_across_identical_rows():
    f = fingerprint({"timestamp_utc": "2026-01-05T10:00:00Z", "venue": "revolut",
                     "kind": "BUY", "asset": "BTC", "quantity": "0.5",
                     "description": "Buy"}, occurrence=0)
    g = fingerprint({"timestamp_utc": "2026-01-05T10:00:00Z", "venue": "revolut",
                     "kind": "BUY", "asset": "BTC", "quantity": "0.5",
                     "description": "Buy"}, occurrence=0)
    assert f == g and len(f) == 64

def test_occurrence_index_separates_genuinely_identical_rows():
    base = {"timestamp_utc": "2026-01-05T10:00:00Z", "venue": "cryptocom",
            "kind": "CASHBACK", "asset": "CRO", "quantity": "0.01",
            "description": "Card cashback"}
    assert fingerprint(base, 0) != fingerprint(base, 1)

def test_quantity_must_be_decimal_not_float():
    with pytest.raises(TypeError):
        Tx(..., quantity=0.5, ...)   # float rejected at construction
```

```python
# tests/test_no_network.py
def test_package_imports_no_network_modules():
    forbidden = {"requests", "urllib.request", "httpx", "socket", "aiohttp"}
    for path in Path("src/cytax").rglob("*.py"):
        tree = ast.parse(path.read_text())
        names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not (names & forbidden), f"{path} imports network module"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/ -v`
Expected: FAIL with import errors for `cytax`.

- [ ] **Step 3: Implement the module**

`fingerprint` builds a canonical `|`-joined string from the dict's keys in sorted order plus the occurrence index, and returns `hashlib.sha256(...).hexdigest()`. `Tx.__post_init__` raises `TypeError` if `quantity`, `eur_value` or `eur_fee` is a `float`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src/cytax tests
git commit -m "feat: canonical models, row fingerprinting and no-network guard"
```

---

### Task 2: Revolut Crypto parser

**Files:**
- Create: `src/cytax/parsers/__init__.py`, `src/cytax/parsers/revolut_crypto.py`
- Test: `tests/test_parser_revolut.py`, `tests/fixtures/revolut_crypto_sample.csv`

**Interfaces:**
- Consumes: `Tx`, `Kind`, `fingerprint` (Task 1)
- Produces: `parse(path: Path) -> list[Tx]`; `matches(header: list[str]) -> bool`

Source columns: `Symbol,Type,Quantity,Price,Value,Fees,Date`. Values carry a `€` prefix. Dates look like `Dec 16, 2017, 9:53:03 PM` in local time.

Type mapping: `Buy`→`BUY`, `Sell`→`SELL`, `Staking reward`→`REWARD`, `Learn reward`→`REWARD`, `Stake`→`NON_EVENT`, `Send`→`TRANSFER_OUT`, `Receive`→`TRANSFER_IN`, `Payment`→`SPEND`. An unlisted Type raises `UnknownKindError` naming the value and source row.

- [ ] **Step 1: Write the failing tests**

```python
def test_parses_buy_with_euro_symbol_and_long_date():
    tx = parse(FIXTURE)[0]
    assert tx.kind is Kind.BUY and tx.asset == "LTC"
    assert tx.quantity == Decimal("0.09178156")
    assert tx.eur_value == Decimal("22.63") and tx.eur_fee == Decimal("0.00")
    assert tx.timestamp_utc == datetime(2017, 12, 16, 19, 53, 3, tzinfo=timezone.utc)

def test_staking_reward_maps_to_reward_kind(): ...
def test_send_and_receive_map_to_transfer_kinds(): ...

def test_unknown_type_raises_naming_the_value():
    with pytest.raises(UnknownKindError, match="Rebate"):
        parse(FIXTURE_WITH_UNKNOWN_TYPE)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_parser_revolut.py -v`
Expected: FAIL, module not found.

- [ ] **Step 3: Implement `parse` and `matches`**

Strip `€` and thousands separators before `Decimal`. Parse the date with the `%b %d, %Y, %I:%M:%S %p` form, localise to `Europe/Nicosia`, convert to UTC. `matches` returns True when the header equals the seven expected columns.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: Revolut Crypto parser"
```

---

### Task 3: Crypto.com App parser

**Files:**
- Create: `src/cytax/parsers/cryptocom_app.py`
- Test: `tests/test_parser_cryptocom.py`, `tests/fixtures/cryptocom_sample.csv`

**Interfaces:**
- Produces: `parse(path: Path) -> list[Tx]`; `matches(header) -> bool`; `KIND_MAP: dict[str, Kind]`

Source columns: `Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,To Amount,Native Currency,Native Amount,Native Amount (in USD),Transaction Kind,Transaction Hash`. `Native Amount` is EUR and is the euro value. Timestamps are already UTC. `Native Amount` carries excessive precision and must be quantised to 2 dp at parse time.

`KIND_MAP` covers all 37 observed kinds. Representative entries: `viban_purchase`→`BUY`, `crypto_viban_exchange`→`SELL`, `crypto_exchange`→`SWAP`, `dust_conversion_debited`→`SWAP`, `dust_conversion_credited`→`NON_EVENT`, `crypto_withdrawal`→`TRANSFER_OUT`, `crypto_deposit`→`TRANSFER_IN`, `crypto_payment`→`SPEND`, `referral_card_cashback`→`CASHBACK`, `card_cashback_reverted`→`CASHBACK`, `crypto_earn_interest_paid`→`INTEREST`, `mco_stake_reward`→`REWARD`, `supercharger_reward_to_app_credited`→`REWARD`, `supercharger_deposit`/`supercharger_withdrawal`→`NON_EVENT`, `crypto_earn_program_created`/`_withdrawn`→`NON_EVENT`, `lockup_lock`/`_unlock`/`_upgrade`→`NON_EVENT`, `admin_wallet_credited`→`UNKNOWN`, `reimbursement`→`UNKNOWN`.

- [ ] **Step 1: Write the failing tests**

```python
def test_swap_captures_both_legs():
    tx = find(parse(FIXTURE), kind=Kind.SWAP)
    assert tx.asset and tx.counter_asset and tx.counter_quantity is not None

def test_native_amount_quantised_to_two_places():
    tx = parse(FIXTURE)[0]
    assert tx.eur_value == Decimal("64.74")

def test_every_observed_kind_is_mapped():
    observed = {row["Transaction Kind"] for row in csv.DictReader(FULL_FIXTURE.open())}
    assert observed <= set(KIND_MAP)

def test_unmapped_kind_becomes_unknown_not_dropped():
    txs = parse(FIXTURE_WITH_NOVEL_KIND)
    assert any(t.kind is Kind.UNKNOWN for t in txs)
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `parse`, `matches` and `KIND_MAP`**

A novel kind maps to `Kind.UNKNOWN` and is kept, so Task 5 can route it to review. Only a malformed row raises.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: Crypto.com App parser with full kind map"
```

---

### Task 4: Ingest, deduplication and row accounting

**Files:**
- Create: `src/cytax/ingest.py`
- Test: `tests/test_ingest.py`

**Interfaces:**
- Consumes: parser `matches`/`parse` (Tasks 2–3)
- Produces: `load_statements(dir: Path) -> Ledger`; `Ledger(transactions: list[Tx], accounting: RowAccounting)`; `RowAccounting(files_read: int, rows_read: int, rows_parsed: int, duplicates_dropped: int, empty_files: list[str], unrecognised_files: list[str])`

Deduplication is by fingerprint across all files, so a byte-identical duplicate export and an overlapping date-range export collapse the same way. Last file wins on tie; order is deterministic by filename.

*Covers Review Focus 1, 2 and 3.*

- [ ] **Step 1: Write the failing tests**

```python
def test_byte_identical_duplicate_files_are_deduplicated(tmp_path):
    shutil.copy(REVOLUT_FIXTURE, tmp_path / "a.csv")
    shutil.copy(REVOLUT_FIXTURE, tmp_path / "b.csv")
    ledger = load_statements(tmp_path)
    assert len(ledger.transactions) == EXPECTED_UNIQUE
    assert ledger.accounting.duplicates_dropped == EXPECTED_UNIQUE

def test_overlapping_date_ranges_collapse_overlap_and_keep_the_rest(tmp_path):
    # full-history file plus a 2026-only file from the same venue
    ledger = load_statements(tmp_path)
    assert len(ledger.transactions) == len(set(t.fingerprint for t in ledger.transactions))
    assert any(t.timestamp_utc.year == 2017 for t in ledger.transactions)
    assert any(t.timestamp_utc.year == 2026 for t in ledger.transactions)

def test_header_only_file_is_recorded_as_empty_not_an_error(tmp_path):
    (tmp_path / "empty.csv").write_text(REVOLUT_HEADER + "\n")
    ledger = load_statements(tmp_path)
    assert ledger.accounting.empty_files == ["empty.csv"]
    assert ledger.transactions == []

def test_unrecognised_file_is_listed_not_silently_skipped(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    assert load_statements(tmp_path).accounting.unrecognised_files == ["notes.txt"]

def test_rows_read_equals_rows_parsed_plus_duplicates(tmp_path):
    a = load_statements(STATEMENTS_FIXTURE_DIR).accounting
    assert a.rows_read == a.rows_parsed + a.duplicates_dropped
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `load_statements` and the accounting dataclasses**

Detect format by header via each parser's `matches`. Build the occurrence index per identical field-set before fingerprinting, so genuinely repeated rows within one file keep distinct identities while the same row across two files collides deliberately.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: statement ingest with dedupe and row accounting"
```

---

### Task 5: Policy configuration and the review round-trip

**Files:**
- Create: `src/cytax/policy.py`, `src/cytax/classify.py`, `policy.toml`
- Test: `tests/test_policy.py`, `tests/test_classify.py`

**Interfaces:**
- Consumes: `Ledger`, `Tx`, `Kind`
- Produces: `Policy.load(path) -> Policy`; `Policy.treatment(category: str) -> Treatment`; `Treatment` enum (`INCOME_AT_MARKET`, `REBATE_ZERO_BASIS`, `NOT_INCOME_MARKET_BASIS`); `classify(ledger, policy, overrides: dict[str, Kind]) -> Classified`; `Classified(transactions, needs_review: list[Tx])`; `write_review(path, needs_review)`; `read_overrides(path) -> dict[str, Kind]`; `OverrideReport(applied: int, orphaned: list[str])`

Shipped defaults mirror the Koinly configuration recorded in the spec so Gate A stays meaningful: staking, interest, rewards and airdrops `INCOME_AT_MARKET`; cashback `INCOME_AT_MARKET`.

- [ ] **Step 1: Write the failing tests**

```python
def test_shipped_defaults_match_the_koinly_configuration():
    p = Policy.load(Path("policy.toml"))
    assert p.treatment("cashback") is Treatment.INCOME_AT_MARKET
    assert p.treatment("staking") is Treatment.INCOME_AT_MARKET

def test_rebate_policy_makes_cashback_a_zero_basis_lot_and_not_income(): ...

def test_unknown_kind_rows_go_to_review():
    c = classify(ledger_with_unknown, policy, overrides={})
    assert [t.kind for t in c.needs_review] == [Kind.UNKNOWN]

def test_override_is_applied_on_rerun_by_fingerprint():
    c = classify(ledger, policy, overrides={KNOWN_FP: Kind.GIFT})
    assert find(c.transactions, fingerprint=KNOWN_FP).kind is Kind.GIFT

def test_orphaned_override_is_reported_loudly():
    report = apply_overrides(ledger, {"deadbeef" * 8: Kind.GIFT})
    assert report.orphaned == ["deadbeef" * 8]
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement policy loading, classification and the review file round-trip**

`review.csv` columns: `fingerprint,timestamp_utc,venue,proposed_kind,corrected_kind,asset,quantity,eur_value,raw_description`. Only `corrected_kind` is read back.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: policy config and review round-trip"
```

---

### Task 6: External-wallet transfers and suspense

**Files:**
- Create: `src/cytax/transfers.py`
- Test: `tests/test_transfers.py`

**Interfaces:**
- Consumes: `Classified`, `Lot`
- Produces: `match_transfers(transactions: list[Tx], window_days: int = 120, tolerance: Decimal = Decimal("0.10")) -> TransferResult`; `TransferResult(pairs: list[tuple[Tx, Tx]], unmatched_out: list[Tx], unmatched_in: list[Tx])`

A `TRANSFER_OUT` moves its lots into suspense keyed by asset. A later `TRANSFER_IN` of the same asset consumes suspense FIFO; any shortfall within tolerance is the network fee and is written off against the lot, not treated as a disposal. Matching does **not** require the two legs to be at different venues.

*Covers Review Focus 5.*

- [ ] **Step 1: Write the failing tests**

```python
def test_same_venue_out_and_back_matches_through_suspense():
    out = tx(Kind.TRANSFER_OUT, "XRP", "1000", venue="revolut", at="2026-02-01")
    back = tx(Kind.TRANSFER_IN, "XRP", "999.5", venue="revolut", at="2026-05-01")
    r = match_transfers([out, back])
    assert r.pairs == [(out, back)] and not r.unmatched_out

def test_cross_venue_out_and_in_also_matches(): ...

def test_shortfall_beyond_tolerance_does_not_match():
    r = match_transfers([tx(Kind.TRANSFER_OUT, "XRP", "1000"),
                         tx(Kind.TRANSFER_IN, "XRP", "500")])
    assert r.pairs == [] and len(r.unmatched_in) == 1

def test_unmatched_incoming_is_reported_not_assumed_zero_cost():
    r = match_transfers([tx(Kind.TRANSFER_IN, "SOL", "10")])
    assert len(r.unmatched_in) == 1
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `match_transfers`**

Greedy oldest-first matching per asset within the window; a candidate matches when `received >= sent * (1 - tolerance)` and `received <= sent`.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: external-wallet transfer matching via suspense"
```

---

### Task 7: FIFO lot engine

**Files:**
- Create: `src/cytax/fifo.py`
- Test: `tests/test_fifo.py`

**Interfaces:**
- Consumes: `Tx`, `Lot`, `Disposal`, `TransferResult`
- Produces: `run_fifo(transactions, opening_balances: list[Lot] | None = None) -> FifoResult`; `FifoResult(disposals: list[Disposal], income: list[IncomeItem], open_lots: dict[str, list[Lot]], exceptions: list[Exception_])`

A swap is one disposal of the outgoing asset and one acquisition of the incoming asset at the same euro value. Income receipts create lots at their euro value, which is also the income figure.

*Covers Review Focus 4.*

- [ ] **Step 1: Write the failing tests**

```python
def test_partial_lot_consumption_leaves_remainder():
    r = run_fifo([buy("BTC", "1.0", "20000"), sell("BTC", "0.4", "12000")])
    assert r.disposals[0].eur_cost == Decimal("8000")
    assert r.open_lots["BTC"][0].quantity == Decimal("0.6")

def test_oldest_lot_consumed_first_across_venues():
    r = run_fifo([buy("ETH", "1", "1000", venue="cryptocom", at="2021-01-01"),
                  buy("ETH", "1", "3000", venue="revolut", at="2026-01-01"),
                  sell("ETH", "1", "2000", venue="revolut", at="2026-06-01")])
    assert r.disposals[0].gain == Decimal("1000")

def test_disposal_without_lot_is_zero_basis_and_flagged():
    r = run_fifo([sell("DOGE", "100", "50")])
    assert r.disposals[0].eur_cost == Decimal("0")
    assert r.disposals[0].gain == Decimal("50")
    assert any(e.code == "MISSING_COST_BASIS" for e in r.exceptions)

def test_opening_balance_lot_is_used_and_marked_asserted():
    r = run_fifo([sell("DOGE", "100", "50")],
                 opening_balances=[Lot(..., eur_cost=Decimal("30"), asserted=True)])
    assert r.disposals[0].eur_cost == Decimal("30")
    assert r.disposals[0].matched[0][0].asserted is True

def test_swap_is_a_disposal_and_an_acquisition_at_the_same_value(): ...

def test_conservation_lots_in_minus_consumed_equals_open():
    r = run_fifo(FULL_FIXTURE)
    for asset in r.open_lots:
        assert acquired(asset) - consumed(asset) == sum(l.quantity for l in r.open_lots[asset])
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `run_fifo`**

One `deque` of `Lot` per asset. Fees on a disposal reduce proceeds; fees on an acquisition increase cost.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: universal FIFO lot engine"
```

---

### Task 8: Year aggregation and the loss ring-fence

**Files:**
- Create: `src/cytax/tax.py`
- Test: `tests/test_tax.py`

**Interfaces:**
- Consumes: `FifoResult`
- Produces: `aggregate(result: FifoResult, year: int) -> YearSummary`; `YearSummary(year, proceeds, cost, net_gain, tax_due, income_by_category: dict[str, Decimal], excluded_mining: Decimal, provisional: bool, missing_basis_count: int, missing_basis_share: Decimal)`

- [ ] **Step 1: Write the failing tests**

```python
def test_losses_offset_gains_within_the_same_year():
    s = aggregate(result_with(gain=1000, loss=400), 2026)
    assert s.net_gain == Decimal("600") and s.tax_due == Decimal("48.00")

def test_net_loss_year_produces_zero_tax_and_no_carry_forward():
    s26 = aggregate(result_with(loss=500), 2026)
    s27 = aggregate(result_with(gain=1000), 2027)
    assert s26.net_gain == Decimal("-500") and s26.tax_due == Decimal("0")
    assert s27.net_gain == Decimal("1000")

def test_mining_is_excluded_from_the_eight_percent_pot():
    s = aggregate(result_with_mining_disposal(), 2026)
    assert s.excluded_mining > 0 and s.net_gain == Decimal("0")

def test_income_is_reported_by_category_and_not_in_net_gain():
    s = aggregate(result_with(interest=62), 2026)
    assert s.income_by_category["interest"] == Decimal("62")
    assert s.net_gain == Decimal("0")

def test_year_boundary_uses_nicosia_local_time():
    # 2026-12-31 23:30 UTC is 2027-01-01 01:30 EET
    s = aggregate(result_with_disposal_at("2026-12-31T23:30:00Z"), 2026)
    assert s.net_gain == Decimal("0")

def test_missing_basis_marks_the_year_provisional():
    s = aggregate(result_with_missing_basis(), 2026)
    assert s.provisional and s.missing_basis_count == 1
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `aggregate`**

Tax is `max(net_gain, 0) * ARTICLE_20E_RATE`, quantised to 2 dp, `ROUND_HALF_UP`.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: Article 20E aggregation with same-year loss ring-fence"
```

---

### Task 9: Sensitivity matrix

**Files:**
- Create: `src/cytax/sensitivity.py`
- Test: `tests/test_sensitivity.py`

**Interfaces:**
- Consumes: `Classified`, `Policy`, `run_fifo`, `aggregate`
- Produces: `sensitivity(classified, year: int, categories: list[str]) -> list[SensitivityRow]`; `SensitivityRow(policy_combination: dict[str, Treatment], net_gain, tax_due, total_income)`

- [ ] **Step 1: Write the failing tests**

```python
def test_every_combination_of_two_categories_is_present():
    rows = sensitivity(classified, 2026, ["cashback", "staking"])
    assert len(rows) == 9   # 3 treatments ** 2 categories

def test_rebate_policy_raises_gain_and_lowers_income_versus_income_policy():
    rows = {frozenset(r.policy_combination.items()): r for r in sensitivity(...)}
    assert rows[REBATE].net_gain > rows[INCOME].net_gain
    assert rows[REBATE].total_income < rows[INCOME].total_income
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement `sensitivity`**

Re-runs FIFO and aggregation once per combination over the already-classified ledger.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: policy sensitivity matrix"
```

---

### Task 10: Reports, CLI and the completeness gate

**Files:**
- Create: `src/cytax/reports.py`, `src/cytax/cli.py`
- Test: `tests/test_reports.py`, `tests/test_completeness.py`

**Interfaces:**
- Consumes: everything above
- Produces: `write_all(outdir: Path, summary, fifo_result, ledger, sensitivity_rows) -> None`; `completeness(ledger, classified, fifo_result) -> CompletenessReport`; `main(argv) -> int`

Outputs: `article20e_summary.txt`, `disposals_<year>.csv`, `income_<year>.csv`, `holdings_<year>.csv`, `exceptions.csv`, `sensitivity.csv`, `review.csv`, `completeness.txt`.

The summary carries a standing note that the eToro parser must exist before any remaining eToro position is sold.

*Covers the Gate C requirement.*

- [ ] **Step 1: Write the failing tests**

```python
def test_every_input_row_is_accounted_for():
    c = completeness(ledger, classified, fifo_result)
    assert c.rows_read == c.processed + c.excluded_with_reason + c.in_exceptions + c.duplicates
    assert c.unaccounted == 0

def test_disposal_schedule_names_every_matched_lot():
    rows = read_csv(outdir / "disposals_2026.csv")
    assert all(r["matched_lots"] for r in rows)

def test_provisional_stamp_present_unless_final():
    assert "PROVISIONAL" in (outdir / "article20e_summary.txt").read_text()

def test_summary_carries_the_etoro_standing_note():
    assert "eToro" in (outdir / "article20e_summary.txt").read_text()

def test_cli_exits_nonzero_when_rows_are_unaccounted_for():
    assert main(["--statements", str(BROKEN_DIR), "--year", "2026"]) == 2
```

- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement the writers and CLI**

CLI flags: `--statements`, `--year`, `--policy`, `--review`, `--opening-balances`, `--outdir`, `--final`. Exit 0 clean, 1 on parse error, 2 when the completeness gate fails.

- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git commit -am "feat: reports, CLI and completeness gate"
```

---

### Task 11: Gate A — Koinly parity

**Files:**
- Create: `tests/test_gate_a_parity.py`, `docs/gate-a-result.md`
- Test: as above

**Interfaces:**
- Consumes: the full pipeline

Target figures recorded from the Koinly portfolio on 2026-12-02 for tax year 2026, with settings EUR / FIFO / universal and the toggle states in the spec: capital gains **EUR 734**, income **EUR 62**, other gains **EUR 0**.

Koinly held Crypto.com App, Ledger and Revolut only. The parity run therefore uses the same venue set, and Koinly's Crypto.com import was about a year stale — so the run is restricted to the transactions Koinly actually held, not the fuller local export.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.gate
def test_engine_reproduces_koinly_2026_figures():
    summary = run_pipeline(KOINLY_EQUIVALENT_STATEMENTS, year=2026,
                           policy=Policy.load("policy.toml"))
    assert abs(summary.net_gain - Decimal("734")) <= Decimal("1")
    assert abs(sum(summary.income_by_category.values()) - Decimal("62")) <= Decimal("1")
```

- [ ] **Step 2: Run the test and record the real divergence**

Run: `pytest tests/test_gate_a_parity.py -v -m gate`
Expected: FAIL initially. Record the actual figures.

- [ ] **Step 3: Investigate and close the gap**

Divergence is diagnostic, not a licence to fit the number. For each difference, identify the cause in the disposal schedule and either fix the engine or document in `docs/gate-a-result.md` why Koinly and the engine legitimately differ. Never widen the tolerance to pass.

- [ ] **Step 4: Run the test to verify it passes, and write up the result**
- [ ] **Step 5: Commit**

```bash
git commit -am "test: Gate A Koinly parity for tax year 2026"
```

---

## Self-Review

- **Spec coverage:** sections 6.1–6.9 map to Tasks 1–10; section 9.3 opening balances to Task 7; 9.4 fingerprints to Tasks 1 and 5; 11 policy and sensitivity to Tasks 5 and 9; 12.3 venue set to Tasks 2–3; 12.4 gates to Tasks 10 and 11. Section 9.5 FX and Gate B are withdrawn by section 12.2 and have no tasks, correctly.
- **Type consistency:** `Tx`, `Lot`, `Disposal`, `IncomeItem`, `Kind`, `Treatment`, `FifoResult`, `YearSummary` are defined once and referenced by the same names throughout.
- **Review Focus:** all five pinned — 1, 2, 3 to Task 4; 4 to Task 7; 5 to Task 6.
- **Proportion:** plan is shorter than the design it implements; code blocks are test assertions and signatures, not implementation bodies.
