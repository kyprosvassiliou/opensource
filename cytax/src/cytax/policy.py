"""Treatment policy for income-like receipts."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]

CATEGORIES = ("staking", "rewards", "interest", "cashback", "airdrops")


class Treatment(str, Enum):
    INCOME_AT_MARKET = "income_at_market"
    REBATE_ZERO_BASIS = "rebate_zero_basis"
    NOT_INCOME_MARKET_BASIS = "not_income_market_basis"


@dataclass(frozen=True)
class Policy:
    treatments: dict[str, Treatment]

    @classmethod
    def load(cls, path: Path) -> "Policy":
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        raw = data.get("treatment", {})
        missing = [c for c in CATEGORIES if c not in raw]
        if missing:
            raise KeyError(f"policy.toml is missing treatments for: {missing}")
        return cls({c: Treatment(raw[c]) for c in CATEGORIES})

    def treatment(self, category: str) -> Treatment:
        if category not in self.treatments:
            raise KeyError(f"unknown treatment category {category!r}")
        return self.treatments[category]

    def with_treatment(self, category: str, treatment: Treatment) -> "Policy":
        if category not in self.treatments:
            raise KeyError(f"unknown treatment category {category!r}")
        return Policy({**self.treatments, category: treatment})
