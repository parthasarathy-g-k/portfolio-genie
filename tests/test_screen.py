"""Screening rules: filters, ordering and the evidence line."""

from __future__ import annotations

from sm.research import screen


def _row(**overrides) -> dict:
    base = {
        "symbol": "TEST",
        "company": "Test Ltd",
        "industry": "Industrials",
        "market": "IN",
        "as_of": "2026-11-30",
        "composite": 70.0,
        "tier": "A",
        "profitability": 70.0,
        "growth": 60.0,
        "balance_sheet": 70.0,
        "cash_quality": 65.0,
        "valuation": 60.0,
        "roe": 22.0,
        "pe": 20.0,
        "pb": 4.0,
        "revenue_cagr": 14.0,
        "stale_valuation": False,
        "close": 100.0,
        "dist_sma200": 0.05,
        "drawdown_52w": -0.10,
        "ret_1y": 0.12,
        "policy_events": 0,
        "policy_amount": 0.0,
        "theme_count": 0,
        "themes": None,
        "held": False,
    }
    base.update(overrides)
    base["reason"] = screen._reason(base)
    return base


def test_min_composite_filters_out_weak_names():
    rows = [_row(composite=54.9), _row(composite=55.0, symbol="KEEP")]
    kept = screen.select_candidates(rows, min_composite=55.0)
    assert [r["symbol"] for r in kept] == ["KEEP"]


def test_stale_valuation_is_kept_and_flagged():
    # The Indian feed has no filings after FY2024, so a stale EPS is the only
    # one that exists. It stays in the list, marked, rather than being dropped.
    rows = [_row(symbol="OLD", stale_valuation=True), _row(symbol="OK")]
    kept = screen.select_candidates(rows)
    assert [r["symbol"] for r in kept] == ["OLD", "OK"]
    assert kept[0]["stale_valuation"] is True


def test_none_composite_is_dropped():
    kept = screen.select_candidates([_row(composite=None)])
    assert kept == []


def test_above_200dma_filter_requires_positive_distance():
    rows = [
        _row(symbol="UP", dist_sma200=0.01),
        _row(symbol="DOWN", dist_sma200=-0.01),
        _row(symbol="MISSING", dist_sma200=None),
    ]
    kept = screen.select_candidates(rows, require_above_200dma=True)
    assert [r["symbol"] for r in kept] == ["UP"]


def test_max_pe_excludes_missing_and_expensive():
    rows = [
        _row(symbol="CHEAP", pe=15.0),
        _row(symbol="RICH", pe=60.0),
        _row(symbol="NOPE", pe=None),
    ]
    kept = screen.select_candidates(rows, max_pe=40.0)
    assert [r["symbol"] for r in kept] == ["CHEAP"]


def test_exclude_held():
    rows = [_row(symbol="HELD", held=True), _row(symbol="FREE", held=False)]
    kept = screen.select_candidates(rows, include_held=False)
    assert [r["symbol"] for r in kept] == ["FREE"]


def test_order_is_tier_then_quality_then_cheaper_valuation():
    rows = [
        _row(symbol="B_HIGH", tier="B", composite=80.0),
        _row(symbol="A_LOW", tier="A", composite=60.0),
        _row(symbol="A_CHEAP", tier="A", composite=60.0, valuation=80.0),
        _row(symbol="A_RICH", tier="A", composite=60.0, valuation=30.0),
    ]
    kept = screen.select_candidates(rows)
    assert [r["symbol"] for r in kept] == [
        "A_CHEAP",
        "A_LOW",
        "A_RICH",
        "B_HIGH",
    ]


def test_suspect_pe_is_named_in_the_reason():
    reason = screen._reason(_row(pe=None, pe_suspect=True))
    assert "no valuation" in reason


def test_reason_carries_the_evidence_not_a_verdict():
    reason = screen._reason(_row(roe=22.0, pe=20.0, revenue_cagr=14.0))
    assert "ROE 22%" in reason
    assert "PE 20" in reason
    assert "rev CAGR 14%" in reason
    for verdict in ("buy", "sell", "strong", "target"):
        assert verdict not in reason.lower()


def test_commodity_universe_is_unique():
    symbols = [(symbol, market) for symbol, market, _, _ in screen.COMMODITY_UNIVERSE]
    assert len(symbols) == len(set(symbols))
