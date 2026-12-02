"""Macro research rows: mapping contract and schema."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pandas as pd

from sm.features.alternatives import format_value
from sm.importers.research import _macro_event

SCHEMA = Path(__file__).parents[1] / "src" / "sm" / "schema.sql"


def _row(**overrides):
    base = {
        "kind": "macro",
        "dimension": "rates",
        "country": "US",
        "series": "FED_FUNDS_UPPER",
        "event_date": "2026-11-04",
        "event_type": "decision",
        "value": "3.75",
        "unit": "pct",
        "stance": "restrictive",
        "symbol": "",
        "theme": "Rates",
        "note": "cut 25bp",
        "source_url": "https://www.federalreserve.gov/",
    }
    base.update(overrides)
    return pd.Series(base)


def test_macro_event_maps_required_fields():
    event = _macro_event(_row())
    assert event is not None
    assert event[1] == "rates"
    assert event[2] == "US"
    assert event[3] == "FED_FUNDS_UPPER"
    assert event[4] == dt.date(2026, 11, 4)
    assert event[5] == "decision"
    assert event[6] == 3.75
    assert event[7] == "pct"
    assert event[8] == "restrictive"
    assert event[12] == "https://www.federalreserve.gov/"


def test_macro_event_allows_dimension_as_kind():
    event = _macro_event(_row(kind="china", dimension=""))
    assert event is not None
    assert event[1] == "china"


def test_macro_event_rejects_unknown_dimension_and_missing_date():
    assert _macro_event(_row(dimension="astrology")) is None
    assert _macro_event(_row(event_date="")) is None


def test_macro_event_allows_qualitative_rows():
    event = _macro_event(_row(value="NA", unit="NA", symbol="exmpl1"))
    assert event is not None
    assert event[6] is None
    assert event[9] == "EXMPL1"


def test_macro_event_normalises_units_and_symbols():
    event = _macro_event(_row(unit="percent", symbol="exmpl2; exmpl3, exmpl4"))
    assert event is not None
    assert event[7] == "pct"
    assert event[9] == "EXMPL2;EXMPL3;EXMPL4"


def test_macro_event_clears_na_symbol_and_keeps_currency_units():
    event = _macro_event(_row(unit="inr_crore", symbol="NA"))
    assert event is not None
    assert event[7] == "inr_cr"
    assert event[9] == ""


def test_macro_event_id_changes_with_symbol():
    first = _macro_event(_row(symbol="EXMPL1"))
    second = _macro_event(_row(symbol="EXMPL2"))
    assert first is not None and second is not None
    assert first[0] != second[0]


def test_format_value_handles_dates_zero_and_units():
    assert format_value(3.75, "pct") == "3.75 pct"
    assert format_value(40000.0, "inr_cr") == "40,000 inr_cr"
    assert format_value(0.0, "bps") == "0 bps"
    assert format_value(20271210.0, "date") == "2027-12-10"
    assert format_value(None, "pct") == "-"


def test_schema_creates_macro_events_table():
    con = duckdb.connect(":memory:")
    con.execute(SCHEMA.read_text(encoding="utf-8"))
    columns = {row[1] for row in con.execute("PRAGMA table_info('macro_events')").fetchall()}
    assert {"dimension", "country", "series", "event_date", "stance", "symbol"} <= columns
