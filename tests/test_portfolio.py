"""XIRR and FIFO lot matching."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb

from sm.importers.zerodha import _read_rows, rebuild_lots
from sm.portfolio.xirr import xirr

SCHEMA = Path(__file__).parents[1] / "src" / "sm" / "schema.sql"


def test_xirr_recovers_known_return():
    flows = [(dt.date(2024, 1, 1), -1000.0), (dt.date(2025, 1, 1), 1100.0)]
    rate = xirr(flows)
    assert rate is not None
    assert abs(rate - 0.10) < 2e-3


def test_xirr_rejects_single_sign():
    assert xirr([(dt.date(2024, 1, 1), -100.0), (dt.date(2024, 6, 1), -200.0)]) is None


def _txn(txn_id, isin, symbol, day, side, qty, price):
    return (txn_id, "test", isin, symbol, day, side, qty, price, "NSE", "EQ", "EQ", "", "t.csv")


def test_fifo_splits_long_and_short_term():
    con = duckdb.connect(":memory:")
    con.execute(SCHEMA.read_text(encoding="utf-8"))
    con.executemany(
        "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _txn("t1", "INE000A01001", "EXMPL", dt.date(2024, 1, 1), "BUY", 10, 100.0),
            _txn("t2", "INE000A01001", "EXMPL", dt.date(2024, 6, 1), "BUY", 10, 120.0),
            _txn("t3", "INE000A01001", "EXMPL", dt.date(2025, 3, 1), "SELL", 15, 150.0),
        ],
    )

    stats = rebuild_lots(con, "test")
    assert stats["closed_matches"] == 2
    assert stats["unallocated_qty"] == 0

    realized = con.execute("SELECT quantity, pnl, term FROM realized ORDER BY buy_date").fetchall()
    assert realized == [(10.0, 500.0, "LONG"), (5.0, 150.0, "SHORT")]

    open_lot = con.execute(
        "SELECT quantity, remaining, price FROM lots WHERE remaining > 0"
    ).fetchall()
    assert open_lot == [(10.0, 5.0, 120.0)]


def test_zerodha_headers_are_mapped(tmp_path):
    path = tmp_path / "tradebook.csv"
    path.write_text(
        "symbol,isin,trade_date,exchange,segment,series,trade_type,quantity,price,trade_id,order_id\n"
        "EXMPL,INE000A01001,15-05-2024,NSE,EQ,EQ,buy,10,1500.5,T1,O1\n",
        encoding="utf-8",
    )
    rows = _read_rows(path)
    assert rows[0]["symbol"] == "EXMPL"
    assert rows[0]["side"] == "buy"
    assert rows[0]["quantity"] == "10"
