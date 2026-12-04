"""Stable row identity across re-exports.

Venues do not all supply a stable per-row id, and the full-year exports are
re-downloaded each January with different row ordering.  Identity is therefore
content-derived: a hash over the row's canonical fields plus an occurrence
index that separates rows which are genuinely identical (repeated identical
cashback amounts, for instance) rather than merging them.
"""
from __future__ import annotations

import hashlib


def fingerprint(fields: dict, occurrence: int = 0) -> str:
    """Return a 64-char hex digest identifying this row.

    ``fields`` is hashed in sorted key order so that caller key ordering
    cannot change the result.
    """
    parts = [f"{key}={fields[key]}" for key in sorted(fields)]
    parts.append(f"#={occurrence}")
    canonical = "|".join(parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
