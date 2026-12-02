"""INDmoney US holdings and trades report import.

The workbook contains either a "Holdings Report" or a "Trades Report" sheet.
Headers sit several rows down, so they are located by content, not position.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

import pandas as pd

from ..db import init_db


def _find_header(raw: pd.DataFrame, required: set[str]) -> int | None:
    for index in range(min(len(raw), 20)):
        cells = {str(value).strip() for value in raw.iloc[index].tolist() if pd.notna(value)}
        if required.issubset(cells):
            return index
    return None


def _columns(raw: pd.DataFrame, header_index: int) -> pd.DataFrame:
    frame = raw.iloc[header_index + 1 :].copy()
    frame.columns = [str(value).strip() for value in raw.iloc[header_index].tolist()]
    return frame


def _col(frame: pd.DataFrame, *tokens: str) -> str | None:
    for column in frame.columns:
        lowered = str(column).lower()
        if all(token in lowered for token in tokens):
            return column
    return None


def _number(value) -> float:
    try:
        if pd.isna(value):
            return 0.0
        return float(str(value).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return 0.0


def _date(value) -> dt.date | None:
    if pd.isna(value):
        return None
    if isinstance(value, (dt.date, dt.datetime)):
        return value.date() if isinstance(value, dt.datetime) else value
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def import_file(path: str | Path, account: str = "indmoney") -> dict:
    path = Path(path)
    sheets = pd.read_excel(path, sheet_name=None, header=None)

    positions = []
    trades = []

    for raw in sheets.values():
        holding_header = _find_header(raw, {"Symbol", "Quantity"})
        if holding_header is not None:
            frame = _columns(raw, holding_header)
            symbol_col = _col(frame, "symbol")
            qty_col = _col(frame, "quantity")
            cost_col = _col(frame, "cost")
            market_col = _col(frame, "market price")
            value_col = _col(frame, "market value")
            name_col = _col(frame, "name")

            for _, row in frame.iterrows():
                symbol = str(row.get(symbol_col, "")).strip().upper() if symbol_col else ""
                quantity = _number(row.get(qty_col)) if qty_col else 0.0
                if not symbol or quantity <= 0:
                    continue
                positions.append(
                    [
                        account,
                        symbol,
                        str(row.get(name_col, "")).strip() if name_col else "",
                        quantity,
                        _number(row.get(cost_col)) if cost_col else 0.0,
                        "USD",
                        path.name,
                        dt.date.today(),
                        _number(row.get(market_col)) if market_col else None,
                        _number(row.get(value_col)) if value_col else None,
                    ]
                )

        trade_header = _find_header(raw, {"Trade Date", "Ticker"})
        if trade_header is not None:
            frame = _columns(raw, trade_header)
            date_col = _col(frame, "trade date")
            ticker_col = _col(frame, "ticker")
            side_col = _col(frame, "side")
            qty_col = _col(frame, "quantity")
            price_col = _col(frame, "price")
            amount_col = _col(frame, "amount")
            commission_col = _col(frame, "commission")

            for _, row in frame.iterrows():
                symbol = str(row.get(ticker_col, "")).strip().upper() if ticker_col else ""
                trade_date = _date(row.get(date_col)) if date_col else None
                if not symbol or trade_date is None:
                    continue
                side = str(row.get(side_col, "")).strip().upper() if side_col else ""
                side = "BUY" if side.startswith("B") else "SELL" if side.startswith("S") else ""
                if not side:
                    continue
                quantity = _number(row.get(qty_col)) if qty_col else 0.0
                price = _number(row.get(price_col)) if price_col else 0.0
                seed = f"{trade_date}|{symbol}|{side}|{quantity}|{price}"
                trades.append(
                    [
                        "IND:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                        account,
                        symbol,
                        trade_date,
                        side,
                        quantity,
                        price,
                        _number(row.get(amount_col)) if amount_col else quantity * price,
                        _number(row.get(commission_col)) if commission_col else 0.0,
                        "USD",
                        path.name,
                    ]
                )

    if not positions and not trades:
        raise ValueError(f"{path.name}: no holdings or trades recognised")

    con = init_db()
    try:
        if positions:
            con.execute("DELETE FROM us_positions WHERE account = ?", [account])
            con.executemany(
                """
                INSERT OR REPLACE INTO us_positions
                    (account, symbol, name, quantity, avg_cost, currency, source,
                     as_of, market_price, market_value)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                positions,
            )
        if trades:
            con.executemany(
                """
                INSERT OR REPLACE INTO us_transactions
                    (txn_id, account, symbol, trade_date, side, quantity, price,
                     amount, commission, currency, source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                trades,
            )
    finally:
        con.close()

    return {
        "file": path.name,
        "positions": len(positions),
        "trades": len(trades),
    }


def summary(account: str | None = None, usdinr: float | None = None) -> list[dict]:
    sql = "SELECT * FROM us_positions WHERE quantity > 0"
    params: list = []
    if account:
        sql += " AND account = ?"
        params.append(account)
    con = init_db()
    try:
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()

    result = []
    for row in rows:
        (
            account_name,
            symbol,
            name,
            quantity,
            avg_cost,
            _currency,
            _source,
            _as_of,
            market_price,
            market_value,
        ) = row
        invested = quantity * avg_cost
        value = market_value if market_value is not None else quantity * (market_price or avg_cost)
        pnl = value - invested
        result.append(
            {
                "account": account_name,
                "symbol": symbol,
                "name": name,
                "quantity": quantity,
                "avg_cost": avg_cost,
                "market_price": market_price,
                "invested": invested,
                "value": value,
                "pnl": pnl,
                "pnl_pct": (pnl / invested * 100.0) if invested else None,
                "value_inr": value * usdinr if usdinr else None,
            }
        )
    return result
