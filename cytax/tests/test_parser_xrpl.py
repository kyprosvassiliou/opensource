from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from cytax.models import Kind
from cytax.parsers.xrpl_account import matches, parse

HEADER = "timestamp_utc,direction,asset,quantity,fee_xrp,tx_hash"


def write(tmp_path, *rows):
    path = tmp_path / "ledger_xrp.csv"
    path.write_text(HEADER + "\n" + "\n".join(rows) + "\n")
    return path


def test_in_and_out_map_to_transfer_kinds(tmp_path):
    path = write(tmp_path,
                 "2022-11-14T15:47:40+00:00,IN,XRP,4003.418276,0.000012,0DA64B39",
                 "2021-04-05T07:31:31+00:00,OUT,XRP,3050,0.00001,D5DD928E")
    kinds = [t.kind for t in parse(path)]
    assert kinds == [Kind.TRANSFER_IN, Kind.TRANSFER_OUT]


def test_quantity_and_timestamp_are_read_exactly(tmp_path):
    tx = parse(write(tmp_path,
                     "2022-11-14T15:47:40+00:00,IN,XRP,4003.418276,0.000012,0DA64B39"))[0]
    assert tx.quantity == Decimal("4003.418276")
    assert tx.timestamp_utc == datetime(2022, 11, 14, 15, 47, 40, tzinfo=timezone.utc)
    assert tx.venue == "ledger"


def test_the_transaction_hash_becomes_the_external_id(tmp_path):
    tx = parse(write(tmp_path,
                     "2021-04-05T07:31:31+00:00,OUT,XRP,3050,0.00001,D5DD928E"))[0]
    assert tx.external_id == "D5DD928E"


def test_no_euro_value_is_claimed(tmp_path):
    """The ledger prices nothing; a transfer does not need a value."""
    tx = parse(write(tmp_path,
                     "2021-04-05T07:31:31+00:00,OUT,XRP,3050,0.00001,D5DD928E"))[0]
    assert tx.eur_value is None


def test_matches_only_its_own_header():
    assert matches(HEADER.split(","))
    assert not matches(["Symbol", "Type", "Quantity", "Price", "Value", "Fees", "Date"])
