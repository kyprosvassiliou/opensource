import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.models import Kind
from cytax.parsers.cryptocom_app import KIND_MAP, matches, parse

FIX = Path("tests/fixtures/cryptocom_sample.csv")
ALL_KINDS = Path("tests/fixtures/cryptocom_all_kinds.csv")
NOVEL = Path("tests/fixtures/cryptocom_novel_kind.csv")


def first(txs, kind):
    return next(t for t in txs if t.kind is kind)


def test_swap_captures_both_legs():
    tx = first(parse(FIX), Kind.SWAP)
    assert tx.asset == "CRO"
    assert tx.quantity == Decimal("1000.0")
    assert tx.counter_asset == "BTC"
    assert tx.counter_quantity == Decimal("0.0025")


def test_native_amount_keeps_full_precision_at_parse_time():
    """Rounding belongs in the reports, not the parser."""
    tx = parse(FIX)[0]
    assert tx.eur_value != Decimal("64.74")
    assert Decimal("64.7440832") < tx.eur_value < Decimal("64.7440833")


def test_timestamps_are_already_utc():
    assert parse(FIX)[0].timestamp_utc == datetime(2025, 9, 4, 15, 42, 16, tzinfo=timezone.utc)


def test_quantity_is_absolute_direction_lives_in_the_kind():
    tx = first(parse(FIX), Kind.TRANSFER_OUT)
    assert tx.quantity == Decimal("95.47")


def test_cashback_and_interest_map_to_their_own_kinds():
    txs = parse(FIX)
    assert first(txs, Kind.CASHBACK).asset == "CRO"
    assert first(txs, Kind.INTEREST).eur_value == Decimal("0.30")


def test_fiat_purchase_maps_to_buy_of_the_received_asset():
    tx = first(parse(FIX), Kind.BUY)
    assert tx.asset == "CRO"
    assert tx.quantity == Decimal("800.0")
    assert tx.eur_value == Decimal("100.00")


def test_every_observed_kind_is_mapped():
    with ALL_KINDS.open(newline="") as fh:
        observed = {row["Transaction Kind"] for row in csv.DictReader(fh)}
    assert observed <= set(KIND_MAP), sorted(observed - set(KIND_MAP))


def test_every_positive_amount_kind_is_now_classified():
    """After Kypros's 2026-12-02 decisions, no inflow row needs review."""
    assert [t for t in parse(ALL_KINDS) if t.kind is Kind.UNKNOWN] == []


def test_unmapped_kind_becomes_unknown_not_dropped():
    txs = parse(NOVEL)
    assert len(txs) == 1 and txs[0].kind is Kind.UNKNOWN


def test_matches_accepts_the_cryptocom_header():
    with FIX.open(newline="") as fh:
        header = next(csv.reader(fh))
    assert matches(header)
    assert not matches(["Symbol", "Type", "Quantity", "Price", "Value", "Fees", "Date"])


def test_sub_cent_native_amounts_keep_their_precision(tmp_path):
    """Rounding at parse time would collapse a thousand tiny cashbacks to zero."""
    path = tmp_path / "c.csv"
    path.write_text(
        "Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
        "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
        "Transaction Kind,Transaction Hash\n"
        "2026-01-01 10:00:00,Card Cashback,CRO,1.0,,,EUR,0.004,0.005,"
        "referral_card_cashback,\n")
    assert parse(path)[0].eur_value == Decimal("0.004")


def test_fee_rebates_are_classified_as_cashback(tmp_path):
    """Kypros confirmed 2026-12-02: card rebates and credits are fee rebates."""
    path = tmp_path / "c.csv"
    header = ("Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
              "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
              "Transaction Kind,Transaction Hash\n")
    path.write_text(header +
        "2026-01-01 10:00:00,Card Rebate: Spotify,CRO,1.0,,,EUR,0.50,0.6,reimbursement,\n"
        "2026-01-02 10:00:00,Adjustment (Credit),CRO,2.0,,,EUR,1.00,1.1,admin_wallet_credited,\n"
        "2026-01-03 10:00:00,Refund from Crypto.com NFT,CRO,3.0,,,EUR,1.50,1.7,crypto_payment_refund,\n")
    assert [t.kind for t in parse(path)] == [Kind.CASHBACK] * 3


def test_a_rebate_reversal_is_a_reversal_not_another_receipt():
    """A clawback removes coins and takes back the income."""
    from cytax.parsers.cryptocom_app import _resolve_kind
    from decimal import Decimal
    assert _resolve_kind("reimbursement_reverted", Decimal("-1")) is Kind.REVERSAL
    assert _resolve_kind("reimbursement", Decimal("1")) is Kind.CASHBACK


def test_dust_conversion_credit_is_an_acquisition_not_a_non_event(tmp_path):
    """Crypto.com books dust conversions as two unlinked rows.

    The debit row carries no To Currency, so the credited coin exists only on
    its own row. Treating that as a non-event loses the acquisition entirely.
    """
    path = tmp_path / "c.csv"
    path.write_text(
        "Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
        "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
        "Transaction Kind,Transaction Hash\n"
        "2026-01-01 10:00:00,Dust,LUNA2,-0.000001,,,EUR,0.00,0.0,dust_conversion_debited,\n"
        "2026-01-01 10:00:01,Dust,CRO,1.65374,,,EUR,0.25,0.28,dust_conversion_credited,\n")
    credit = [t for t in parse(path) if t.asset == "CRO"][0]
    assert credit.kind is Kind.BUY
    assert credit.quantity == Decimal("1.65374")
    assert credit.eur_value == Decimal("0.25")


def test_wallet_swap_credit_is_also_an_acquisition(tmp_path):
    path = tmp_path / "c.csv"
    path.write_text(
        "Timestamp (UTC),Transaction Description,Currency,Amount,To Currency,"
        "To Amount,Native Currency,Native Amount,Native Amount (in USD),"
        "Transaction Kind,Transaction Hash\n"
        "2026-02-01 10:00:00,Swap,SOL,2.0,,,EUR,120.00,130.0,crypto_wallet_swap_credited,\n")
    assert parse(path)[0].kind is Kind.BUY
