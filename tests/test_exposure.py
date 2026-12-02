"""Derived macro exposure map: weights, expansion and direction."""

from __future__ import annotations

import datetime as dt

from sm.features.exposure import aggregate, direction, stance_weight


def _row(symbol, theme, day, stance, note="n", source="u", dimension="china"):
    return {
        "symbol": symbol,
        "theme": theme,
        "dimension": dimension,
        "event_date": day,
        "stance": stance,
        "note": note,
        "source_url": source,
    }


def test_stance_weight_maps_both_vocabularies():
    assert stance_weight("india_tailwind") == 1.0
    assert stance_weight("supportive") == 1.0
    assert stance_weight("india_headwind") == -1.0
    assert stance_weight("hawkish_hold") == -0.5
    assert stance_weight("unknown-label") == 0.0
    assert stance_weight(None) == 0.0


def test_direction_thresholds():
    assert direction(0.4, 3, 1) == "tailwind"
    assert direction(-0.4, 1, 3) == "headwind"
    assert direction(0.0, 2, 2) == "mixed"
    assert direction(0.0, 0, 0) == "neutral"


def test_aggregate_expands_multi_symbol_rows():
    rows = [
        _row("EXMPL1;EXMPL2", "china_plus_one", dt.date(2026, 11, 1), "india_tailwind"),
        _row("EXMPL1", "rare_earths", dt.date(2026, 10, 1), "india_headwind"),
    ]
    out = aggregate(rows, as_of=dt.date(2026, 11, 30))
    pairs = {(row["symbol"], row["theme"]) for row in out}
    assert pairs == {
        ("EXMPL1", "china_plus_one"),
        ("EXMPL2", "china_plus_one"),
        ("EXMPL1", "rare_earths"),
    }


def test_aggregate_weights_recency_and_counts():
    rows = [
        _row("EXMPL1", "semiconductors", dt.date(2026, 11, 1), "india_tailwind"),
        _row("EXMPL1", "semiconductors", dt.date(2025, 11, 1), "india_headwind"),
        _row("EXMPL2", "semiconductors", dt.date(2025, 11, 1), "india_tailwind"),
    ]
    out = aggregate(rows, as_of=dt.date(2026, 11, 30), half_life=365)
    first = next(row for row in out if row["symbol"] == "EXMPL1")
    second = next(row for row in out if row["symbol"] == "EXMPL2")
    assert first["events"] == 2
    assert second["events"] == 1
    assert first["evidence"] > second["evidence"]
    assert first["tilt"] > 0  # recent tailwind outweighs older headwind
    assert second["direction"] == "tailwind"


def test_aggregate_tags_source_dimensions():
    rows = [
        _row("EXMPL1", "china_plus_one", dt.date(2026, 11, 1), "india_tailwind", dimension="china"),
        _row("EXMPL1", "semiconductors", dt.date(2026, 10, 1), "supportive", dimension="tech"),
        _row("EXMPL1", "semiconductors", dt.date(2026, 9, 1), "supportive", dimension="tech"),
    ]
    out = {row["theme"]: row for row in aggregate(rows, as_of=dt.date(2026, 11, 30))}
    assert out["china_plus_one"]["dimensions"] == "china"
    assert out["semiconductors"]["dimensions"] == "tech"


def test_aggregate_skips_rows_without_symbol_or_theme():
    rows = [
        _row("", "rates", dt.date(2026, 1, 1), "neutral"),
        _row("EXMPL1", "", dt.date(2026, 1, 1), "neutral"),
    ]
    assert aggregate(rows, as_of=dt.date(2026, 11, 30)) == []


def test_future_event_does_not_reduce_weight():
    rows = [
        _row("EXMPL3", "defence", dt.date(2027, 1, 1), "supportive"),
    ]
    out = aggregate(rows, as_of=dt.date(2026, 11, 30))
    assert out[0]["evidence"] == round(1.0 / 3.0, 3)
