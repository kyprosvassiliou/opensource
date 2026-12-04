"""Match coins leaving for an external wallet against coins coming back.

Ledger is custody, not a data source, so a round trip shows up as an outgoing
leg and an incoming leg with nothing in between.  Crucially the two legs can
be at the *same* venue - Revolut out to Ledger, Revolut in again months later.
A rule that required different venues would book a phantom disposal on the way
out and a zero-basis acquisition on the way back, overstating the 8% twice.

Matching is deliberately conservative: an incoming leg that cannot be tied to
an earlier outgoing one is reported, never assumed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from .models import Kind, Tx

DEFAULT_WINDOW_DAYS = 120
DEFAULT_TOLERANCE = Decimal("0.10")


@dataclass
class TransferResult:
    pairs: list[tuple[Tx, Tx]] = field(default_factory=list)
    unmatched_out: list[Tx] = field(default_factory=list)
    unmatched_in: list[Tx] = field(default_factory=list)

    def fee_for(self, out: Tx) -> Decimal:
        """Coin units lost in transit for a matched outgoing leg."""
        for sent, received in self.pairs:
            if sent is out or sent.fingerprint == out.fingerprint:
                return sent.quantity - received.quantity
        return Decimal("0")

    @property
    def matched_fingerprints(self) -> set[str]:
        return {tx.fingerprint for pair in self.pairs for tx in pair}


def match_transfers(
    transactions: list[Tx],
    window_days: int = DEFAULT_WINDOW_DAYS,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> TransferResult:
    result = TransferResult()
    window = timedelta(days=window_days)

    outgoing: dict[str, list[Tx]] = {}
    incoming: list[Tx] = []
    for tx in sorted(transactions, key=lambda t: t.timestamp_utc):
        if tx.kind is Kind.TRANSFER_OUT:
            outgoing.setdefault(tx.asset, []).append(tx)
        elif tx.kind is Kind.TRANSFER_IN:
            incoming.append(tx)

    claimed: set[int] = set()
    for received in incoming:
        candidates = outgoing.get(received.asset, [])
        match = None
        for sent in candidates:  # oldest first
            if id(sent) in claimed:
                continue
            if sent.timestamp_utc > received.timestamp_utc:
                continue
            if received.timestamp_utc - sent.timestamp_utc > window:
                continue
            floor = sent.quantity * (Decimal("1") - tolerance)
            if floor <= received.quantity <= sent.quantity:
                match = sent
                break
        if match is None:
            result.unmatched_in.append(received)
        else:
            claimed.add(id(match))
            result.pairs.append((match, received))

    result.pairs.sort(key=lambda pair: pair[0].timestamp_utc)
    for legs in outgoing.values():
        result.unmatched_out.extend(s for s in legs if id(s) not in claimed)
    result.unmatched_out.sort(key=lambda t: t.timestamp_utc)
    return result
