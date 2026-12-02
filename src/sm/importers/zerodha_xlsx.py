"""Zerodha Console holdings XLSX import.

The holdings export carries no buy dates, but it does carry long-term quantity,
average price, ISIN and scheme ISINs. That is enough for allocation, P&L and
tax-term-aware trims; exact XIRR still needs a tradebook.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pandas as pd

from ..db import init_db
from .mf import catalogue, match_scheme


def _read_sheet(path: Path, sheet: str) -> pd.DataFrame:
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    header_index = None
    for index, row in raw.iterrows():
        cells = {str(value).strip() for value in row.tolist() if pd.notna(value)}
        if "Symbol" in cells and "ISIN" in cells:
            header_index = index
            break
    if header_index is None:
        raise ValueError(f"{path.name}/{sheet}: no Symbol/ISIN header row")
    frame = pd.read_excel(path, sheet_name=sheet, header=header_index)
    frame.columns = [str(column).strip() for column in frame.columns]
    frame = frame[frame["Symbol"].notna()].copy()
    return frame


def _number(value) -> float:
    try:
        if pd.isna(value):
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def import_equity(path: str | Path, account: str = "zerodha") -> dict:
    path = Path(path)
    frame = _read_sheet(path, "Equity")

    rows = []
    for _, item in frame.iterrows():
        symbol = re.sub(r"-(E|BE)$", "", str(item["Symbol"]).strip().upper())
        isin = str(item["ISIN"]).strip()
        price = _number(item.get("Average Price"))
        total = _number(item.get("Quantity Available"))
        long_qty = _number(item.get("Quantity Long Term"))
        if not symbol or total <= 0 or price <= 0:
            continue
        short_qty = max(total - long_qty, 0.0)

        if long_qty > 0:
            rows.append(
                [
                    f"SNAP:{account}:{isin}:L",
                    account,
                    isin,
                    symbol,
                    None,
                    long_qty,
                    long_qty,
                    price,
                    "zerodha_holdings",
                    "LONG",
                ]
            )
        if short_qty > 0:
            rows.append(
                [
                    f"SNAP:{account}:{isin}:S",
                    account,
                    isin,
                    symbol,
                    None,
                    short_qty,
                    short_qty,
                    price,
                    "zerodha_holdings",
                    "SHORT",
                ]
            )

    con = init_db()
    try:
        con.execute(
            "DELETE FROM lots WHERE account = ? AND source = 'zerodha_holdings'",
            [account],
        )
        if rows:
            con.executemany(
                """
                INSERT OR REPLACE INTO lots
                    (lot_id, account, isin, symbol, buy_date, quantity, remaining,
                     price, source, term)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
    finally:
        con.close()
    return {"file": path.name, "lots": len(rows), "symbols": len({r[3] for r in rows})}


def _isin_to_code(con) -> dict[str, tuple[str, str]]:
    frame = con.execute(
        """
        SELECT scheme_code, scheme_name, isin_growth, isin_reinvest
        FROM mf_nav
        QUALIFY row_number() OVER (
          PARTITION BY scheme_code ORDER BY nav_date DESC
        ) = 1
        """
    ).fetchall()
    mapping = {}
    for code, name, growth, reinvest in frame:
        for isin in (growth, reinvest):
            if isin and str(isin).strip() not in {"-", ""}:
                mapping[str(isin).strip()] = (name, code)
    return mapping


def import_funds(path: str | Path, account: str = "zerodha-mf") -> dict:
    path = Path(path)
    frame = _read_sheet(path, "Mutual Funds")

    con = init_db()
    try:
        by_isin = _isin_to_code(con)
        cat = catalogue(con)
        records, unmatched = [], []

        for _, item in frame.iterrows():
            name = str(item["Symbol"]).strip()
            isin = str(item["ISIN"]).strip()
            units = _number(item.get("Quantity Available"))
            cost = _number(item.get("Average Price"))
            if not name or units <= 0 or cost <= 0:
                continue

            matched = by_isin.get(isin)
            if matched is None:
                guess, *_ = match_scheme(name, cat)
                if guess is None:
                    unmatched.append({"name": name, "isin": isin})
                    continue
                matched = (guess["name"], guess["code"])

            scheme_name, scheme_code = matched
            records.append(
                [
                    account,
                    scheme_code,
                    scheme_name,
                    units,
                    cost,
                    None,
                    f"{path.name}:{isin}",
                ]
            )

        con.execute("DELETE FROM mf_positions WHERE account = ?", [account])
        if records:
            con.executemany(
                """
                INSERT OR REPLACE INTO mf_positions
                    (account, scheme_code, scheme_name, units, avg_cost, buy_date, source)
                VALUES (?,?,?,?,?,?,?)
                """,
                records,
            )
    finally:
        con.close()

    return {
        "file": path.name,
        "funds": len(records),
        "unmatched": unmatched,
    }


def reconcile(path: str | Path, account: str = "zerodha") -> dict:
    """Add opening transactions for holdings missing from the tradebook.

    Uses the holdings average price and long/short split. Synthetic dates are
    only used to place the lot in the correct tax bucket; they are labelled
    OPEN and flagged in the result.
    """
    from ..importers.zerodha import rebuild_lots

    path = Path(path)
    frame = _read_sheet(path, "Equity")
    today = dt.date.today()
    added = []

    con = init_db()
    try:
        for _, item in frame.iterrows():
            isin = str(item["ISIN"]).strip()
            symbol = re.sub(r"-(E|BE)$", "", str(item["Symbol"]).strip().upper())
            held = _number(item.get("Quantity Available"))
            average = _number(item.get("Average Price"))
            long_qty = _number(item.get("Quantity Long Term"))
            if held <= 0 or average <= 0 or not isin:
                continue

            bought = con.execute(
                "SELECT coalesce(sum(quantity),0) FROM transactions WHERE account=? AND isin=? AND side='BUY'",
                [account, isin],
            ).fetchone()[0]
            sold = con.execute(
                "SELECT coalesce(sum(quantity),0) FROM transactions WHERE account=? AND isin=? AND side='SELL'",
                [account, isin],
            ).fetchone()[0]
            gap = held - (float(bought or 0) - float(sold or 0))
            if gap <= 1e-6:
                continue

            long_gap = min(gap, long_qty)
            short_gap = gap - long_gap
            records = []
            if long_gap > 0:
                records.append(
                    [
                        f"OPEN:{account}:{isin}:L",
                        account,
                        isin,
                        symbol,
                        today - dt.timedelta(days=500),
                        "BUY",
                        long_gap,
                        average,
                        "NSE",
                        "EQ",
                        "EQ",
                        "",
                        "reconcile",
                    ]
                )
            if short_gap > 0:
                records.append(
                    [
                        f"OPEN:{account}:{isin}:S",
                        account,
                        isin,
                        symbol,
                        today - dt.timedelta(days=100),
                        "BUY",
                        short_gap,
                        average,
                        "NSE",
                        "EQ",
                        "EQ",
                        "",
                        "reconcile",
                    ]
                )
            con.executemany(
                """
                INSERT OR REPLACE INTO transactions
                    (txn_id, account, isin, symbol, trade_date, side, quantity, price,
                     exchange, segment, series, order_id, raw_file)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                records,
            )
            added.append({"symbol": symbol, "quantity": round(gap, 3)})

        if added:
            rebuild_lots(con, account)
    finally:
        con.close()

    return {"file": path.name, "added": added}


def import_file(path: str | Path, account: str = "zerodha") -> dict:
    path = Path(path)
    equity = import_equity(path, account)
    funds = import_funds(path)
    return {"equity": equity, "funds": funds}
