"""Validation helpers: rank IC and quintile spread."""

from __future__ import annotations

import pandas as pd

from sm.backtest.validation import ic, quintile_spread


def test_ic_is_positive_when_score_orders_returns():
    group = pd.DataFrame({"score": [10, 20, 30, 40, 50], "fwd": [-0.05, -0.02, 0.0, 0.03, 0.06]})
    value = ic(group)
    assert value is not None
    assert abs(value - 1.0) < 1e-9


def test_ic_is_negative_when_score_inverts_returns():
    group = pd.DataFrame({"score": [10, 20, 30, 40, 50], "fwd": [0.06, 0.03, 0.0, -0.02, -0.05]})
    value = ic(group)
    assert value is not None
    assert abs(value + 1.0) < 1e-9


def test_ic_needs_five_observations():
    group = pd.DataFrame({"score": [1, 2, 3], "fwd": [0.1, 0.2, 0.3]})
    assert ic(group) is None


def test_quintile_spread():
    group = pd.DataFrame(
        {
            "score": list(range(10)),
            "fwd": [i * 0.01 for i in range(10)],
        }
    )
    spread = quintile_spread(group)
    assert spread is not None
    assert spread > 0
