"""PE construction: bounds and EPS consistency."""

from __future__ import annotations

import datetime as dt

from sm.scoring.fundamental import _metrics


def _row(**overrides) -> dict:
    base = {
        "revenue": 10_000.0,
        "net_income": 1_000.0,
        "equity": 5_000.0,
        "total_assets": 8_000.0,
        "operating_income": 1_500.0,
        "total_debt": 1_000.0,
        "cfo": 1_200.0,
        "capex": 200.0,
        "eps_diluted": 10.0,
        "shares_diluted": 100.0,
        "period_end": dt.date.today(),
        "sector": None,
    }
    base.update(overrides)
    return base


def test_pe_is_price_over_eps():
    metrics = _metrics(_row(), [], 100.0)
    assert round(metrics["pe"], 2) == 10.0


def test_pe_below_three_is_dropped_as_artefact():
    # price 100, eps 40 -> PE 2.5, almost always a units/one-off problem
    metrics = _metrics(_row(eps_diluted=40.0, net_income=4_000.0), [], 100.0)
    assert metrics["pe"] is None


def test_pe_above_five_hundred_is_dropped():
    metrics = _metrics(_row(eps_diluted=0.1, net_income=10.0), [], 100.0)
    assert metrics["pe"] is None


def test_inconsistent_eps_against_net_income_is_dropped():
    # implied EPS is 10; a reported 60 is not the same number
    metrics = _metrics(_row(eps_diluted=60.0), [], 100.0)
    assert metrics["pe"] is None


def test_consistent_eps_is_kept():
    metrics = _metrics(_row(eps_diluted=9.8), [], 100.0)
    assert metrics["pe"] is not None


def test_stale_eps_still_produces_a_multiple():
    old = dt.date.today() - dt.timedelta(days=900)
    metrics = _metrics(_row(period_end=old), [], 100.0)
    assert metrics["stale_valuation"] is True
    assert metrics["pe"] == 10.0
