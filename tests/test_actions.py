"""Corporate actions: split adjustment, dividend entitlement, ratio parsing."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb

from sm.importers.corporate_actions import parse_ratio
from sm.importers.zerodha import rebuild_lots

SCHEMA = Path(__file__).parents[1] / "src" / "sm" / "schema.sql"


def _con():
    con = duckdb.connect(":memory:")
    con.execute(SCHEMA.read_text(encoding="utf-8"))
    return con


def _txn(txn_id, day, side, qty, price):
    return (
        txn_id,
        "test",
        "INE000A01001",
        "EXMPL",
        day,
        side,
        qty,
        price,
        "NSE",
        "EQ",
        "EQ",
        "",
        "t.csv",
    )


def test_ratio_parsing():
    assert parse_ratio("2:1", "SPLIT") == 2.0
    assert parse_ratio("10/1", "SPLIT") == 10.0
    assert parse_ratio("1:1", "BONUS") == 2.0
    assert parse_ratio("1", "BONUS") == 2.0


def test_split_adjusts_lots_before_fifo():
    con = _con()
    con.executemany(
        "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _txn("b1", dt.date(2024, 1, 1), "BUY", 10, 1000.0),
            _txn("s1", dt.date(2025, 1, 1), "SELL", 100, 100.0),
        ],
    )
    con.execute(
        "INSERT INTO corporate_actions VALUES (?,?,?,?,?,?,?)",
        ["INE000A01001", "EXMPL", dt.date(2024, 6, 1), "SPLIT", 10.0, None, "test"],
    )

    stats = rebuild_lots(con, "test")
    assert stats["unallocated_qty"] == 0
    assert stats["closed_matches"] == 1
    row = con.execute("SELECT quantity, buy_price, pnl, term FROM realized").fetchone()
    assert row == (100.0, 100.0, 0.0, "LONG")
    assert con.execute("SELECT count(*) FROM lots WHERE remaining > 0").fetchone()[0] == 0


def test_dividend_uses_quantity_held_on_ex_date():
    con = _con()
    con.executemany(
        "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _txn("b1", dt.date(2024, 1, 1), "BUY", 10, 100.0),
            _txn("b2", dt.date(2024, 3, 1), "BUY", 5, 110.0),  # bought ON ex-date
        ],
    )
    con.execute(
        "INSERT INTO corporate_actions VALUES (?,?,?,?,?,?,?)",
        ["INE000A01001", "EXMPL", dt.date(2024, 3, 1), "DIVIDEND", None, 5.0, "test"],
    )

    stats = rebuild_lots(con, "test")
    assert stats["dividends"] == 1
    row = con.execute("SELECT quantity, amount_per_share, gross_amount FROM dividends").fetchone()
    assert row == (10.0, 5.0, 50.0)
