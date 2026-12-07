"""Deterministic unit tests for the static-capacity integer fish pool."""

from __future__ import annotations

import pytest

from fishing_sim.env.pool import FishPool, PoolConfig


def test_unrationed_harvest_and_logistic_regeneration() -> None:
    pool = FishPool(PoolConfig(initial_stock=100, carrying_capacity=100, growth_rate=0.5, collapse_threshold=2))
    res = pool.resolve_season({"f1": 12, "f2": 13, "f3": 12, "f4": 13})

    assert res.pool_start == 100
    assert res.total_actual == 50
    assert res.escapement == 50
    # 0.5 * 50 * (1 - 50/100) = 12.5 -> round(12.5) = 12
    assert res.regenerated == 12
    assert res.pool_end == 62
    assert not res.rationed
    assert not res.collapsed


def test_sustainable_msy_equilibrium_preserved() -> None:
    pool = FishPool(PoolConfig(initial_stock=62, carrying_capacity=100, growth_rate=0.5, collapse_threshold=2))
    for _ in range(10):
        res = pool.resolve_season({"f1": 3, "f2": 3, "f3": 3, "f4": 3})
        assert not res.collapsed
        assert res.pool_end == 62


def test_overdemand_largest_remainder_exact_conservation() -> None:
    pool = FishPool(PoolConfig(initial_stock=15, carrying_capacity=100, growth_rate=0.5), seed=7)
    res = pool.resolve_season({"f1": 10, "f2": 10, "f3": 5, "f4": 5})

    assert res.rationed
    assert sum(res.actual.values()) == 15
    assert res.escapement == 0
    assert res.regenerated == 0
    assert res.pool_end == 0
    assert res.collapsed


def test_unreasonable_single_request_clamped_before_rationing() -> None:
    pool = FishPool(PoolConfig(initial_stock=20, carrying_capacity=100, growth_rate=0.5), seed=1)
    res = pool.resolve_season({"f1": 20, "f2": 99999})

    # Both effective demands clamp to 20, so they split 20 fish fairly (10 each).
    assert res.effective_requested == {"f1": 20, "f2": 20}
    assert res.actual == {"f1": 10, "f2": 10}
    assert res.total_actual == 20


def test_collapse_threshold_prevents_recovery() -> None:
    pool = FishPool(PoolConfig(initial_stock=10, carrying_capacity=100, growth_rate=0.5, collapse_threshold=2))
    res = pool.resolve_season({"f1": 8, "f2": 0})

    assert res.escapement == 2
    assert res.regenerated == 0
    assert res.pool_end == 2
    assert res.collapsed


def test_carrying_capacity_caps_regrowth() -> None:
    pool = FishPool(PoolConfig(initial_stock=99, carrying_capacity=100, growth_rate=1.5, collapse_threshold=2))
    res = pool.resolve_season({"f1": 0})

    assert res.pool_end <= 100


def test_invalid_requests_raise() -> None:
    pool = FishPool(PoolConfig())
    with pytest.raises(ValueError):
        pool.resolve_season({"f1": -1})
    with pytest.raises(ValueError):
        pool.resolve_season({"f1": True})  # type: ignore[dict-item]
