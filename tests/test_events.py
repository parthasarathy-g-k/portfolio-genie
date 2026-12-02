"""Event engine maths and NSE event parsing."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from sm.connectors.nse_events import _date as parse_date
from sm.connectors.nse_events import category_for
from sm.research import events


def _series(seed: int = 7, periods: int = 400) -> tuple[pd.Series, pd.Series]:
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2024-01-01", periods=periods)
    bench_returns = rng.normal(0.0004, 0.008, periods)
    stock_returns = 1.2 * bench_returns + rng.normal(0, 0.002, periods)
    bench = pd.Series(np.cumprod(1 + bench_returns) * 100, index=index)
    stock = pd.Series(np.cumprod(1 + stock_returns) * 100, index=index)
    return stock, bench


def test_market_model_recovers_beta():
    rng = np.random.default_rng(3)
    bench = rng.normal(0, 0.01, 500)
    stock = 0.0002 + 1.5 * bench + rng.normal(0, 0.001, 500)
    alpha, beta, sigma = events.market_model(stock, bench)
    assert abs(beta - 1.5) < 0.02
    assert abs(alpha - 0.0002) < 0.0005
    assert sigma > 0


def test_reaction_is_small_without_a_special_move():
    stock, bench = _series()
    when = stock.index[299].date()
    measured = events.reaction(stock, bench, when, window=5)
    assert measured is not None
    assert abs(measured["car"]) < 0.02


def test_reaction_captures_a_jump_in_the_event_window():
    stock, bench = _series()
    stock.iloc[300:] *= 1.06
    when = stock.index[299].date()
    measured = events.reaction(stock, bench, when, window=1)
    assert measured is not None
    assert measured["car"] > 0.03


def test_reaction_returns_none_when_history_is_too_short():
    stock, bench = _series(periods=80)
    when = stock.index[60].date()
    assert events.reaction(stock, bench, when, window=20) is None


def test_verdict_thresholds():
    assert events.verdict(10, 3.0, (0.01, 0.01)) == "insufficient sample"
    assert events.verdict(25, 1.2, (0.01, 0.01)) == "no distinguishable effect"
    assert events.verdict(25, 2.5, (0.01, -0.02)) == "suggestive (unstable)"
    assert events.verdict(25, 2.5, (0.01, 0.02)) == "robust in this sample"


def test_cluster_t_divides_by_independent_units():
    # Twenty rows from five stocks must not be tested as twenty observations.
    values = [0.02] * 4 + [0.03] * 4 + [0.01] * 4 + [0.025] * 4 + [0.015] * 4
    pooled = events._t(values)
    units = [0.02, 0.03, 0.01, 0.025, 0.015]
    clustered = events._t(units)
    assert pooled is not None and clustered is not None
    # Same mean, but the unit-level standard error is larger.
    assert abs(pooled) > abs(clustered)
    assert events._t([0.02, 0.03]) is None  # fewer than three is not a test


def test_event_id_is_deterministic():
    first = events._event_id("ann", "12345")
    second = events._event_id("ann", "12345")
    third = events._event_id("ann", "12346")
    assert first == second
    assert first != third


def test_announcement_category_mapping():
    assert category_for("Bagging/Receiving of orders/contracts") == "order"
    assert category_for("Financial Results") == "earnings"
    assert category_for("Dividend") == "dividend"
    assert category_for("Board Meeting Intimation") == "board"
    assert category_for("Credit Rating") == "credit"
    assert category_for("Analyst Meet") == "corporate"


def test_announcement_date_parsing():
    assert parse_date("13-Nov-2026 18:31:09") == dt.date(2026, 11, 13)
    assert parse_date("01-Dec-2026") == dt.date(2026, 12, 1)
    assert parse_date(None) is None


def test_event_csv_date_formats():
    from sm.importers.events import _date as import_date

    assert import_date("2024-06-04") == dt.date(2024, 6, 4)
    assert import_date("04-06-2024") == dt.date(2024, 6, 4)
    assert import_date("04-Jun-2024") == dt.date(2024, 6, 4)
    assert import_date("not a date") is None


def test_priority_puts_macro_before_board_meetings():
    macro = {"scope": "market", "category": "rates"}
    board = {"scope": "symbol", "category": "board"}
    assert events.priority(macro) < events.priority(board)
