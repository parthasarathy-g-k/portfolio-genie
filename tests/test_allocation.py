"""Allocation caps, inverse-vol weights, and risk metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd

from sm.portfolio.allocation import (
    Constraints,
    apply_constraints,
    cap_sector,
    cap_single,
    erc_weights,
    inverse_vol_weights,
    risk_metrics,
    target_weights,
)


def test_single_cap_preserves_total():
    weights = cap_single({"a": 0.6, "b": 0.3, "c": 0.1}, 0.4)
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert max(weights.values()) <= 0.4 + 1e-9


def test_sector_cap_preserves_total():
    sectors = {"a": "IT", "b": "IT", "c": "IT", "d": "FMCG"}
    weights = cap_sector({"a": 0.4, "b": 0.35, "c": 0.2, "d": 0.05}, sectors, 0.5)
    assert sum(weights[s] for s in ("a", "b", "c")) <= 0.5 + 1e-9
    assert abs(sum(weights.values()) - 1.0) < 1e-9


def test_inverse_vol_prefers_lower_volatility():
    weights = inverse_vol_weights({"low": 0.1, "high": 0.4})
    assert weights["low"] > weights["high"]


def test_target_weights_respect_constraints_and_deployment():
    weights = target_weights(
        {"a": 0.1, "b": 0.2, "c": 0.3},
        {"a": "X", "b": "X", "c": "Y"},
        Constraints(single_cap=0.5, sector_cap=0.6, cash_floor=0.1, min_weight=0.0),
        deploy=0.9,
    )
    assert abs(sum(weights.values()) - 0.9) < 1e-9
    assert max(weights.values()) <= 0.5 + 1e-9
    assert weights["a"] + weights["b"] <= 0.6 + 1e-9


def test_erc_equalises_risk_contributions():

    rng = np.random.default_rng(7)
    returns = pd.DataFrame(
        rng.normal(0, 0.01, size=(300, 4)),
        columns=["a", "b", "c", "d"],
    )
    weights = erc_weights(returns)
    vector = np.array([weights[s] for s in returns.columns])
    covariance = returns.cov().to_numpy() * 252
    contribution = vector * (covariance @ vector)
    share = contribution / contribution.sum()
    assert share.max() - share.min() < 1e-3


def test_erc_downweights_correlated_cluster():

    rng = np.random.default_rng(11)
    common = rng.normal(0, 0.01, 300)
    returns = pd.DataFrame(
        {
            "a": common,
            "b": common,
            "c": rng.normal(0, 0.01, 300),
        }
    )
    weights = erc_weights(returns)
    assert abs(weights["a"] - weights["b"]) < 1e-3
    assert weights["c"] > weights["a"]


def test_max_positions_is_respected():
    vols = {f"s{i}": 0.1 + i * 0.01 for i in range(30)}
    sectors = {f"s{i}": "X" for i in range(30)}
    weights = target_weights(
        vols,
        sectors,
        Constraints(single_cap=1.0, sector_cap=1.0, min_weight=0.0, max_positions=10),
        deploy=0.9,
    )
    assert len(weights) <= 10
    assert abs(sum(weights.values()) - 0.9) < 1e-9


def test_caps_still_hold_after_position_pruning():
    vols = {f"s{i}": 0.10 for i in range(30)}
    sectors = {f"s{i}": "X" for i in range(30)}
    weights = apply_constraints(
        inverse_vol_weights(vols),
        sectors,
        Constraints(single_cap=0.08, sector_cap=1.0, min_weight=0.0, max_positions=20),
        deploy=0.95,
    )
    assert len(weights) <= 20
    assert max(weights.values()) <= 0.08 + 1e-9
    assert abs(sum(weights.values()) - 0.95) < 1e-6


def test_deployment_reduced_when_position_capacity_binds():
    weights = apply_constraints(
        {"a": 1.0, "b": 1.0, "c": 1.0},
        {"a": "X", "b": "Y", "c": "Z"},
        Constraints(single_cap=0.15, sector_cap=1.0, max_positions=20),
        deploy=0.95,
    )
    assert max(weights.values()) <= 0.15 + 1e-9
    assert abs(sum(weights.values()) - 0.45) < 1e-6


def test_tax_estimate_applies_exemption_and_cess():
    from sm.portfolio.allocation import estimate_tax

    tax, taxable, used = estimate_tax(200_000, long_term=True, exemption_left=125_000)
    assert used == 125_000
    assert taxable == 75_000
    assert abs(tax - 75_000 * 0.13) < 1e-6

    tax, _, _ = estimate_tax(100_000, long_term=True, exemption_left=125_000)
    assert tax == 0

    tax, _, _ = estimate_tax(100_000, long_term=False)
    assert abs(tax - 100_000 * 0.208) < 1e-6


def test_effective_n_for_equal_weights():
    index = pd.date_range("2025-01-01", periods=50, freq="B")
    returns = pd.DataFrame({name: [0.01, -0.01] * 25 for name in ("a", "b", "c")}, index=index)
    metrics = risk_metrics({"a": 1 / 3, "b": 1 / 3, "c": 1 / 3}, returns, 1.0)
    assert abs(metrics["effective_n"] - 3.0) < 1e-9
