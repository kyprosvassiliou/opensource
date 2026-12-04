"""Turn a Revolut PDF statement's text into reward_values.csv.

    pdftotext -layout Revolut-dec-2026.pdf revolut.txt
    python -m cytax.tools.reward_values revolut.txt reward_values.csv
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from ..pdf_rewards import extract_reward_values, to_overlay_rows

COLUMNS = ["date", "asset", "quantity", "eur_value", "eur_fee"]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 1
    text = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
    rows = list(to_overlay_rows(extract_reward_values(text)))
    with Path(argv[1]).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} reward valuations to {argv[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
