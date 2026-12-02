"""Exposure event study: summary stats and verdict thresholds."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from sm.backtest.exposure_validation import _forward, _summary, _verdict


def test_summary_splits_tailwind_and_headwind():
    data = pd.DataFrame(
        [
            {"sign": 1.0, "fwd": 0.10},
            {"sign": 1.0, "fwd": 0.04},
            {"sign": -1.0, "fwd": -0.06},
            {"sign": -1.0, "fwd": 0.02},
            {"sign": 0.0, "fwd": 0.50},
        ]
    )
    stats = _summary(data)
    assert stats["tailwind_n"] == 2
    assert stats["headwind_n"] == 2
    assert stats["tailwind_mean"] == pytest.approx(0.07)
    assert stats["headwind_mean"] == pytest.approx(-0.02)
    assert stats["spread"] > 0
    assert stats["hit_rate"] == 0.75  # 3 of 4 classified events went the right way


def test_verdict_flags_small_samples():
    stats = {
        "tailwind_n": 5,
        "headwind_n": 3,
        "spread": 0.05,
        "t_stat": 3.0,
    }
    assert _verdict(stats, dates=4) == "insufficient sample"


def test_verdict_no_edge_when_spread_negative():
    stats = {
        "tailwind_n": 15,
        "headwind_n": 15,
        "spread": -0.02,
        "t_stat": -1.0,
    }
    assert _verdict(stats, dates=12) == "no edge in this sample"


def test_forward_uses_next_trading_day_and_horizon():
    index = pd.date_range("2026-01-01", periods=30, freq="D")
    series = pd.Series(range(100, 130), index=index, dtype=float)
    # 2026-01-03 is a Saturday; enter at the next close (01-04 = 103), then 5 sessions.
    value = _forward(series, dt.date(2026, 1, 3), 5)
    assert value == (108.0 / 103.0 - 1.0)
    # A trading-day event also enters the following session, not the same close.
    value = _forward(series, dt.date(2026, 1, 5), 5)
    assert value == (110.0 / 105.0 - 1.0)
    assert _forward(series, dt.date(2026, 1, 25), 10) is None
