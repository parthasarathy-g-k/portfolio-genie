"""Technical score behaviour on synthetic trends."""

from __future__ import annotations

import numpy as np
import pandas as pd

from sm.features.technical import compute
from sm.scoring.technical import score


def _frame(values: np.ndarray) -> pd.DataFrame:
    index = pd.date_range("2025-01-01", periods=len(values), freq="B")
    close = pd.Series(values, index=index, dtype=float)
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1_000_000.0,
        },
        index=index,
    )


def test_uptrend_scores_strong():
    result = score(compute(_frame(np.linspace(100, 200, 260))))
    assert result["trend"] == 100
    assert result["composite"] > 65
    assert result["above_200dma"] is True


def test_downtrend_scores_weak():
    result = score(compute(_frame(np.linspace(200, 100, 260))))
    assert result["trend"] < 30
    assert result["composite"] < 40
    assert result["above_200dma"] is False


def test_contrarian_variant_inverts_directional_factors():
    frame = _frame(np.linspace(100, 200, 260))
    trending = score(compute(frame))
    contrarian = score(compute(frame), variant="contrarian")
    assert contrarian["trend"] == 100 - trending["trend"]
    assert contrarian["volume"] == trending["volume"]


def test_relative_strength_requires_benchmark():
    stock = compute(_frame(np.linspace(100, 150, 260)))
    assert stock["relative_6m"] is None

    benchmark = _frame(np.linspace(100, 110, 260))
    with_bench = compute(_frame(np.linspace(100, 150, 260)), benchmark)
    assert with_bench["relative_6m"] is not None
    assert with_bench["relative_6m"] > 0
