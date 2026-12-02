"""Scoring helpers: percentile, CAGR, and bank-aware metrics."""

from __future__ import annotations

import datetime as dt

from sm.scoring.fundamental import _cagr, _metrics, _percentile


def test_percentile_handles_zero_and_inversion():
    values = [10, 20, 30, 40]
    assert _percentile(values, 10) == 25.0
    assert _percentile(values, 40) == 100.0
    assert _percentile(values, 10, invert=True) == 75.0


def test_percentile_requires_enough_peers():
    assert _percentile([10, 20], 20) is None


def test_cagr_uses_a_fixed_window():
    history = [
        {"period_end": dt.date(2021, 3, 31), "revenue": 100.0},
        {"period_end": dt.date(2022, 3, 31), "revenue": 110.0},
        {"period_end": dt.date(2023, 3, 31), "revenue": 121.0},
        {"period_end": dt.date(2024, 3, 31), "revenue": 133.1},
    ]
    value = _cagr(history, "revenue")
    assert value is not None
    assert abs(value - 10.0) < 0.2


def test_cagr_refuses_a_single_interval():
    history = [
        {"period_end": dt.date(2023, 3, 31), "revenue": 100.0},
        {"period_end": dt.date(2024, 3, 31), "revenue": 120.0},
    ]
    assert _cagr(history, "revenue") is None


def test_metrics_for_corporate_uses_debt_to_equity():
    row = {
        "revenue": 1000.0,
        "net_income": 100.0,
        "equity": 500.0,
        "total_assets": 800.0,
        "operating_income": 200.0,
        "total_debt": 100.0,
        "cfo": 120.0,
        "capex": 20.0,
        "eps_diluted": 10.0,
        "shares_diluted": 10.0,
        "period_end": dt.date.today(),
        "sector": None,
    }
    m = _metrics(row, [], price=150.0)
    assert m["roe"] == 20.0
    assert m["debt_to_equity"] == 0.2
    assert m["pe"] == 15.0
    assert m["is_bank"] is False


def test_metrics_for_bank_ignores_debt_to_equity():
    row = {
        "revenue": 2000.0,
        "net_income": 200.0,
        "equity": 1000.0,
        "total_assets": 10000.0,
        "operating_income": 400.0,
        "total_debt": 3000.0,
        "cfo": 50.0,
        "capex": 10.0,
        "eps_diluted": 20.0,
        "shares_diluted": 10.0,
        "period_end": dt.date.today(),
        "sector": "bank",
    }
    m = _metrics(row, [], price=300.0)
    assert m["debt_to_equity"] is None
    assert m["equity_to_assets"] == 10.0
    assert m["is_bank"] is True
