"""Regime classification from trend, breadth, VIX and drawdown."""

from __future__ import annotations

from sm.features.regime import score_regime


def test_strong_market_is_risk_on():
    result = score_regime(
        close=25000,
        sma50=24000,
        sma200=23000,
        breadth=80,
        vix_percentile=20,
        drawdown=-0.03,
    )
    assert result["state"] == "risk_on"
    assert result["score"] >= 65


def test_breakdown_is_crisis():
    result = score_regime(
        close=20000,
        sma50=22000,
        sma200=23000,
        breadth=10,
        vix_percentile=95,
        drawdown=-0.30,
    )
    assert result["state"] == "crisis"
    assert result["score"] < 25


def test_missing_inputs_are_renormalised_not_zeroed():
    result = score_regime(
        close=25000,
        sma50=24000,
        sma200=23000,
        breadth=None,
        vix_percentile=None,
        drawdown=-0.02,
    )
    assert result["score"] is not None
    assert result["state"] == "risk_on"
