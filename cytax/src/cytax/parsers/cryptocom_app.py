"""Crypto.com App statement parser.

The export's ``Native Amount`` column is already EUR, which is what keeps the
whole engine offline: no price feed is needed for this venue.  It carries
absurd precision and is quantised to cents here, once.

Direction lives in the kind, not in the sign: quantities are stored absolute.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from ..fingerprint import fingerprint
from ..models import Kind, Tx
from ..money import to_decimal

VENUE = "cryptocom"
HEADER = [
    "Timestamp (UTC)", "Transaction Description", "Currency", "Amount",
    "To Currency", "To Amount", "Native Currency", "Native Amount",
    "Native Amount (in USD)", "Transaction Kind", "Transaction Hash",
]
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

#: Every transaction kind observed in Kypros's exports, mapped to the engine's
#: own vocabulary.  A kind absent from this map becomes ``Kind.UNKNOWN`` and is
#: routed to review rather than dropped.
KIND_MAP: dict[str, Kind] = {
    # acquisitions
    "viban_purchase": Kind.BUY,
    "recurring_buy_order": Kind.BUY,
    # disposals
    "crypto_viban_exchange": Kind.SELL,
    "crypto_exchange": Kind.SWAP,
    "dust_conversion_debited": Kind.SWAP,
    "crypto_wallet_swap_debited": Kind.SWAP,
    "crypto_payment": Kind.SPEND,
    # The credit halves of a conversion.  Crypto.com writes these as separate
    # rows and leaves To Currency empty on the debit row, so the two legs are
    # never linked: the credited coin exists only here.  Treating it as a
    # non-event loses the acquisition and understates the holding.
    "dust_conversion_credited": Kind.BUY,
    "crypto_wallet_swap_credited": Kind.BUY,
    # movements
    "crypto_withdrawal": Kind.TRANSFER_OUT,
    "crypto_to_exchange_transfer": Kind.TRANSFER_OUT,
    "crypto_deposit": Kind.TRANSFER_IN,
    "exchange_to_crypto_transfer": Kind.TRANSFER_IN,
    # income
    "referral_card_cashback": Kind.CASHBACK,
    "card_cashback_reverted": Kind.CASHBACK,
    "crypto_earn_interest_paid": Kind.INTEREST,
    "mco_stake_reward": Kind.REWARD,
    "supercharger_reward_to_app_credited": Kind.REWARD,
    "rewards_platform_deposit_credited": Kind.REWARD,
    "referral_bonus": Kind.REWARD,
    "referral_gift": Kind.REWARD,
    "pay_checkout_reward": Kind.REWARD,
    "campaign_reward": Kind.REWARD,
    # internal moves that change no holding
    "supercharger_deposit": Kind.NON_EVENT,
    "supercharger_withdrawal": Kind.NON_EVENT,
    "crypto_earn_program_created": Kind.NON_EVENT,
    "crypto_earn_program_withdrawn": Kind.NON_EVENT,
    "lockup_lock": Kind.NON_EVENT,
    "lockup_unlock": Kind.NON_EVENT,
    "lockup_upgrade": Kind.NON_EVENT,
    "card_top_up": Kind.NON_EVENT,
    "trading.limit_order.cash_account.sell_lock": Kind.NON_EVENT,
    "trading.limit_order.cash_account.sell_unlock": Kind.NON_EVENT,
    # direction decided by the sign of Amount
    "crypto_transfer": Kind.UNKNOWN,
    # Fee rebates. Confirmed by Kypros 2026-12-02: the card rebates are
    # subscription cashback and the credits are refunds of overcharged fees.
    # A negative amount on any of these is a clawback and still goes to review,
    # because reversing income is not the same as receiving it.
    "admin_wallet_credited": Kind.CASHBACK,
    "reimbursement": Kind.CASHBACK,
    "reimbursement_reverted": Kind.CASHBACK,
    "crypto_payment_refund": Kind.CASHBACK,
}

#: Kinds whose direction is carried by the sign of ``Amount``.
SIGNED_TRANSFERS = {"crypto_transfer"}


def _abs_or_none(value):
    return None if value is None else abs(value)


def matches(header: list[str]) -> bool:
    return [h.strip() for h in header] == HEADER


#: Kinds that only make sense as an inflow.  A negative amount on one of these
#: is a clawback or reversal, not another receipt, and booking it as a receipt
#: would double the income and invent coins that were taken back.
#: BUY is excluded deliberately: on a viban_purchase the Amount column is the
#: fiat leg leaving the account, so a negative amount there is correct.
INFLOW_ONLY = {Kind.CASHBACK, Kind.REWARD, Kind.INTEREST, Kind.AIRDROP,
               Kind.TRANSFER_IN}


def _resolve_kind(raw_kind: str, amount) -> Kind:
    if raw_kind in SIGNED_TRANSFERS:
        return Kind.TRANSFER_IN if amount > 0 else Kind.TRANSFER_OUT
    kind = KIND_MAP.get(raw_kind, Kind.UNKNOWN)
    if kind in INFLOW_ONLY and amount < 0:
        # A clawback of something previously received: it removes coins and
        # takes back the income, which is not the same as receiving more.
        return Kind.REVERSAL
    return kind


def parse(path: Path) -> list[Tx]:
    path = Path(path)
    rows: list[Tx] = []
    seen: dict[tuple, int] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            raw_kind = (row.get("Transaction Kind") or "").strip()
            if not raw_kind:
                continue
            amount = to_decimal(row["Amount"])
            kind = _resolve_kind(raw_kind, amount)
            asset = (row["Currency"] or "").strip()
            quantity = abs(amount)
            counter_asset = (row.get("To Currency") or "").strip() or None
            counter_quantity = (
                abs(to_decimal(row["To Amount"])) if counter_asset else None
            )
            # A fiat purchase is an acquisition of the asset received, not a
            # disposal of euro: swap the legs so the lot lands on the crypto.
            if kind is Kind.BUY and counter_asset:
                asset, counter_asset = counter_asset, asset
                quantity, counter_quantity = counter_quantity, quantity
            timestamp = datetime.strptime(
                row["Timestamp (UTC)"].strip(), TIME_FORMAT
            ).replace(tzinfo=timezone.utc)
            identity = {
                "timestamp_utc": timestamp.isoformat(),
                "venue": VENUE,
                "kind": kind.value,
                "asset": asset,
                "quantity": str(quantity),
                "description": (row.get("Transaction Description") or "").strip(),
            }
            key = tuple(sorted(identity.items()))
            occurrence = seen.get(key, 0)
            seen[key] = occurrence + 1
            rows.append(
                Tx(
                    timestamp_utc=timestamp,
                    venue=VENUE,
                    kind=kind,
                    asset=asset,
                    quantity=quantity,
                    counter_asset=counter_asset,
                    counter_quantity=counter_quantity,
                    eur_value=_abs_or_none(to_decimal(row["Native Amount"], blank=None)),
                    eur_fee=to_decimal(None),
                    source_file=path.name,
                    source_row=index,
                    raw_description=(row.get("Transaction Description") or "").strip(),
                    external_id=(row.get("Transaction Hash") or "").strip() or None,
                    fingerprint=fingerprint(identity, occurrence),
                )
            )
    return rows
