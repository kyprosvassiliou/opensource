from pathlib import Path

import pytest

from cytax.policy import Policy, Treatment, CATEGORIES


def test_shipped_defaults_match_the_koinly_configuration():
    p = Policy.load(Path("policy.toml"))
    assert p.treatment("cashback") is Treatment.INCOME_AT_MARKET
    assert p.treatment("staking") is Treatment.INCOME_AT_MARKET
    assert p.treatment("interest") is Treatment.INCOME_AT_MARKET
    assert p.treatment("rewards") is Treatment.INCOME_AT_MARKET
    assert p.treatment("airdrops") is Treatment.INCOME_AT_MARKET


def test_every_category_has_a_default():
    p = Policy.load(Path("policy.toml"))
    assert {c: p.treatment(c) for c in CATEGORIES}


def test_unknown_category_is_rejected_loudly():
    with pytest.raises(KeyError):
        Policy.load(Path("policy.toml")).treatment("biscuits")


def test_treatment_can_be_overridden_in_memory():
    p = Policy.load(Path("policy.toml")).with_treatment(
        "cashback", Treatment.REBATE_ZERO_BASIS)
    assert p.treatment("cashback") is Treatment.REBATE_ZERO_BASIS
    assert p.treatment("staking") is Treatment.INCOME_AT_MARKET
