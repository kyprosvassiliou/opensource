"""Universal FIFO lot engine.

One queue per asset, shared across every venue, because Cyprus cost tracking
is universal rather than per-wallet.  Each disposal records exactly which lots
it consumed; that linkage is the schedule the Tax Department would ask for.

A disposal with no lot behind it is never dropped and never guessed: it is
computed at zero cost - the most expensive outcome, never the cheapest - and
recorded as an exception so the run is stamped provisional.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Iterable

from .classify import Decision, category_of
from .lost import LostAsset, LostLot
from .models import (DISPOSAL_KINDS, INCOME_KINDS, Disposal, ExceptionRow,
                     IncomeItem, Kind, Lot, Tx)

ZERO = Decimal("0")


@dataclass
class FifoResult:
    disposals: list[Disposal] = field(default_factory=list)
    income: list[IncomeItem] = field(default_factory=list)
    open_lots: dict[str, list[Lot]] = field(default_factory=dict)
    exceptions: list[ExceptionRow] = field(default_factory=list)
    lost: list[LostLot] = field(default_factory=list)


def _acquire(queues, asset, lot: Lot) -> None:
    queues.setdefault(asset, deque()).append(lot)


def _consume(queues, asset: str, quantity: Decimal):
    """Take ``quantity`` of ``asset`` from the front of the queue.

    Returns the lots consumed with the amount taken from each, the euro cost
    of what was taken, and whatever quantity could not be covered.  Cost is
    computed as each lot is taken, never re-derived from mutated state.
    """
    taken: list[tuple[Lot, Decimal, Decimal]] = []
    cost = ZERO
    queue = queues.get(asset, deque())
    remaining = quantity
    while remaining > ZERO and queue:
        lot = queue[0]
        if lot.quantity <= remaining:
            taken.append((lot, lot.quantity, lot.eur_cost))
            cost += lot.eur_cost
            remaining -= lot.quantity
            queue.popleft()
        else:
            unit = lot.eur_cost / lot.quantity if lot.quantity > ZERO else ZERO
            part = unit * remaining
            taken.append((lot, remaining, part))
            cost += part
            lot.eur_cost -= part
            lot.quantity -= remaining
            remaining = ZERO
    return taken, cost, remaining


def _write_off(queues, asset: str, quantity: Decimal) -> None:
    """Remove units lost to a network fee, leaving their cost on the survivors."""
    queue = queues.get(asset, deque())
    remaining = quantity
    while remaining > ZERO and queue:
        lot = queue[0]
        if lot.quantity <= remaining:
            remaining -= lot.quantity
            queue.popleft()
        else:
            lot.quantity -= remaining
            remaining = ZERO


def run_fifo(
    transactions: list[Tx],
    opening_balances: list[Lot] | None = None,
    transfers=None,
    decisions: dict[str, Decision] | None = None,
    lost_assets: list[LostAsset] | None = None,
) -> FifoResult:
    result = FifoResult()
    decisions = decisions or {}
    queues: dict[str, deque[Lot]] = {}

    # Lots are consumed in place, so the caller's opening balances are copied:
    # a caller that runs the engine more than once (the sensitivity matrix does)
    # must see the same starting position every time.
    for lot in sorted(opening_balances or [], key=lambda l: l.acquired_utc):
        _acquire(queues, lot.asset, replace(lot))

    matched = transfers.matched_fingerprints if transfers else set()
    fee_by_out = {}
    if transfers:
        for sent, received in transfers.pairs:
            fee_by_out[sent.fingerprint] = sent.quantity - received.quantity

    for tx in sorted(transactions, key=lambda t: (t.timestamp_utc, t.fingerprint)):
        # A venue that states no euro value has not stated zero.  Rows that
        # need one are flagged so they reach review rather than being valued
        # at nothing: Revolut leaves the Value column empty on staking rewards.
        value_missing = tx.eur_value is None and tx.kind not in {
            Kind.NON_EVENT, Kind.UNKNOWN, Kind.TRANSFER_OUT, Kind.TRANSFER_IN}
        if value_missing:
            result.exceptions.append(ExceptionRow(
                "MISSING_VALUE", tx.fingerprint,
                f"{tx.venue} {tx.raw_description!r} on {tx.timestamp_utc.date()} "
                f"({tx.quantity} {tx.asset}) states no euro value"))
        value = tx.eur_value if tx.eur_value is not None else ZERO

        if tx.kind is Kind.NON_EVENT:
            continue

        if tx.kind is Kind.REVERSAL:
            taken, cost, shortfall = _consume(queues, tx.asset, tx.quantity)
            if shortfall > ZERO:
                result.exceptions.append(ExceptionRow(
                    "REVERSAL_WITHOUT_LOT", tx.fingerprint,
                    f"{tx.raw_description!r} claws back {shortfall} {tx.asset} "
                    "that was never recorded as received"))
            category = category_of(tx) or "rewards"
            if value > ZERO:
                result.income.append(IncomeItem(
                    tx.timestamp_utc, category, tx.asset, -tx.quantity,
                    -value, tx.fingerprint))
            continue

        if tx.kind is Kind.UNKNOWN:
            result.exceptions.append(ExceptionRow(
                "UNCLASSIFIED", tx.fingerprint,
                f"{tx.venue} {tx.raw_description!r} was never classified"))
            continue

        if tx.kind is Kind.BUY:
            _acquire(queues, tx.asset, Lot(tx.timestamp_utc, tx.asset, tx.quantity,
                                           value + tx.eur_fee, tx.fingerprint))
            continue

        if tx.kind is Kind.MINING:
            _acquire(queues, tx.asset, Lot(tx.timestamp_utc, tx.asset, tx.quantity,
                                           value, tx.fingerprint, in_scope=False))
            continue

        if tx.kind in INCOME_KINDS:
            decision = decisions.get(tx.fingerprint)
            zero_basis = bool(decision and decision.zero_basis)
            is_income = bool(decision and decision.is_income)
            _acquire(queues, tx.asset, Lot(tx.timestamp_utc, tx.asset, tx.quantity,
                                           ZERO if zero_basis else value,
                                           tx.fingerprint))
            if is_income and not value_missing:
                result.income.append(IncomeItem(
                    tx.timestamp_utc, decision.category, tx.asset, tx.quantity,
                    value, tx.fingerprint))
            continue

        if tx.kind is Kind.TRANSFER_OUT:
            if tx.fingerprint in matched:
                _write_off(queues, tx.asset, fee_by_out.get(tx.fingerprint, ZERO))
            else:
                result.exceptions.append(ExceptionRow(
                    "UNMATCHED_TRANSFER_OUT", tx.fingerprint,
                    f"{tx.quantity} {tx.asset} left {tx.venue} and never came back; "
                    "lots held open at original cost"))
            continue

        if tx.kind is Kind.TRANSFER_IN:
            if tx.fingerprint not in matched:
                _acquire(queues, tx.asset, Lot(tx.timestamp_utc, tx.asset,
                                               tx.quantity, value, tx.fingerprint))
                result.exceptions.append(ExceptionRow(
                    "UNMATCHED_TRANSFER_IN", tx.fingerprint,
                    f"{tx.quantity} {tx.asset} arrived at {tx.venue} with no matching "
                    "outgoing leg; basis taken from the statement value"))
            continue

        if tx.kind in DISPOSAL_KINDS:
            taken, cost, shortfall = _consume(queues, tx.asset, tx.quantity)
            if shortfall > ZERO:
                result.exceptions.append(ExceptionRow(
                    "MISSING_COST_BASIS", tx.fingerprint,
                    f"{shortfall} {tx.asset} disposed of on {tx.timestamp_utc.date()} "
                    "with no acquisition lot; computed at zero cost"))
            proceeds = value - tx.eur_fee
            # A disposal that consumes both mining-origin and bought lots is
            # split at the lot boundary: mining sits outside Article 20E, and
            # letting one mined unit carry nine bought ones out of the 8% pot
            # (or the reverse) would misstate the charge either way.
            for scope in (True, False):
                part = [(lot, qty, lot_cost) for lot, qty, lot_cost in taken
                        if lot.in_scope is scope]
                if not part and not (scope and not taken):
                    continue
                share = (sum(q for _, q, _ in part) / tx.quantity
                         if tx.quantity else ZERO) if taken else Decimal("1")
                part_cost = sum((c for _, _, c in part), ZERO)
                part_proceeds = proceeds * share
                result.disposals.append(Disposal(
                    timestamp_utc=tx.timestamp_utc, asset=tx.asset,
                    quantity=sum((q for _, q, _ in part), ZERO) or tx.quantity,
                    eur_proceeds=part_proceeds, eur_fee=tx.eur_fee * share,
                    matched=part, eur_cost=part_cost,
                    gain=part_proceeds - part_cost, in_scope=scope,
                    priced=not value_missing, fingerprint=tx.fingerprint))
            if tx.kind is Kind.SWAP and tx.counter_asset and tx.counter_quantity:
                _acquire(queues, tx.counter_asset,
                         Lot(tx.timestamp_utc, tx.counter_asset, tx.counter_quantity,
                             value, tx.fingerprint))
            continue

    for loss in sorted(lost_assets or [], key=lambda l: l.when):
        taken, cost, shortfall = _consume(queues, loss.asset, loss.quantity)
        if taken:
            result.lost.append(LostLot(
                when=loss.when, asset=loss.asset,
                quantity=loss.quantity - shortfall, eur_cost=cost,
                reason=loss.reason))
        if shortfall > ZERO:
            result.exceptions.append(ExceptionRow(
                "LOST_WITHOUT_LOT", f"lost:{loss.asset}",
                f"{shortfall} {loss.asset} recorded as lost ({loss.reason}) but "
                "never recorded as held"))

    result.open_lots = {asset: list(queue) for asset, queue in queues.items() if queue}
    return result
