"""PE construction: bounds and EPS consistency."""

from __future__ import annotations

import datetime as dt

from sm.scoring.fundamental import _composite, _metrics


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


def test_negative_equity_has_no_roe_pb_or_debt_ratio():
    # Buyback-heavy balance sheet: liabilities exceed assets.
    metrics = _metrics(_row(equity=-2_000.0, total_debt=1_000.0), [], 100.0)
    assert metrics["roe"] is None
    assert metrics["pb"] is None
    assert metrics["debt_to_equity"] is None
    assert metrics["negative_equity"] is True


def test_negative_equity_is_never_a_cheap_pb():
    # Before the fix this came out negative and ranked as the cheapest name.
    metrics = _metrics(_row(equity=-500.0), [], 100.0)
    assert metrics["pb"] is None or metrics["pb"] > 0


def test_pb_is_not_derived_from_an_untrusted_eps():
    # Price 85 with EPS 52 gives PE 1.6, which the guard drops as an artefact.
    # The share count implied by net/EPS is then not trusted for P/B either.
    metrics = _metrics(_row(eps_diluted=52.0, net_income=5_200.0), [], 85.0)
    assert metrics["pe"] is None
    assert metrics["pb"] is None


def test_split_like_mismatch_is_flagged_not_guessed():
    metrics = _metrics(_row(eps_diluted=52.0, net_income=5_200.0), [], 85.0)
    assert metrics["pe"] is None
    assert metrics["pe_suspect"] is True


def test_normal_pe_is_not_flagged():
    metrics = _metrics(_row(), [], 100.0)
    assert metrics["pe_suspect"] is False


def test_pb_is_kept_when_pe_is_trusted():
    metrics = _metrics(_row(), [], 100.0)
    assert metrics["pe"] is not None
    assert metrics["pb"] is not None


def test_composite_needs_three_pillars():
    parts = {
        "profitability": 80.0,
        "growth": None,
        "balance_sheet": None,
        "cash_quality": None,
        "valuation": 60.0,
    }
    assert _composite(parts, too_old=False) is None


def test_composite_with_three_pillars_is_scored():
    parts = {
        "profitability": 80.0,
        "growth": 60.0,
        "balance_sheet": None,
        "cash_quality": 40.0,
        "valuation": 60.0,
    }
    assert _composite(parts, too_old=False) is not None


def test_filing_older_than_three_years_gets_no_composite():
    parts = {
        "profitability": 90.0,
        "growth": 90.0,
        "balance_sheet": 90.0,
        "cash_quality": 90.0,
        "valuation": 90.0,
    }
    assert _composite(parts, too_old=True) is None


def test_too_old_filing_is_flagged():
    old = dt.date.today() - dt.timedelta(days=1500)
    metrics = _metrics(_row(period_end=old), [], 100.0)
    assert metrics["too_old"] is True


def test_recent_lagging_filing_is_stale_but_not_too_old():
    lagging = dt.date.today() - dt.timedelta(days=900)
    metrics = _metrics(_row(period_end=lagging), [], 100.0)
    assert metrics["stale_valuation"] is True
    assert metrics["too_old"] is False
