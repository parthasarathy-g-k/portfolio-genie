"""High-risk sleeve flags and constants."""

from __future__ import annotations

from sm.research import highrisk


def _row(**overrides) -> dict:
    base = {
        "composite": 60.0,
        "tier": "B",
        "roe": 12.0,
        "pe": 25.0,
        "vol_1y": 0.20,
        "max_dd_1y": -0.20,
    }
    base.update(overrides)
    return base


def test_missing_fundamentals_is_flagged():
    flags = highrisk._risk_flags(_row(composite=None, roe=None, pe=None))
    assert "no fundamentals" in flags


def test_loss_making_is_flagged():
    flags = highrisk._risk_flags(_row(roe=-8.0, pe=None))
    assert "loss-making" in flags
    assert "no positive PE" in flags


def test_high_volatility_and_drawdown_are_flagged():
    flags = highrisk._risk_flags(_row(vol_1y=0.42, max_dd_1y=-0.51))
    assert "vol 42%" in flags
    assert "drawdown -51%" in flags


def test_clean_row_has_no_flags():
    assert highrisk._risk_flags(_row()) == []


def test_sleeve_ceilings_are_stricter_than_name_ceiling():
    assert highrisk.MAX_SINGLE_WEIGHT < highrisk.MAX_SLEEVE_WEIGHT
    assert highrisk.MAX_SLEEVE_WEIGHT <= 0.10
