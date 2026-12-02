"""US position lots, XIRR and tax estimate.

India taxes foreign shares at 12.5% after 24 months; short-term gains are taxed
at the investor's slab. We use 30% as a placeholder and say so.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict, deque

from ..db import init_db, query
from ..importers import indmoney
from .xirr import xirr as compute_xirr

LONG_TERM_DAYS = 730
CESS = 0.04
LTCG_RATE = 0.125 * (1 + CESS)
STCG_RATE = 0.30 * (1 + CESS)  # slab assumption


def rebuild(account: str = "indmoney") -> dict:
    con = init_db()
    try:
        con.execute("DELETE FROM us_lots WHERE account = ?", [account])
        con.execute("DELETE FROM us_realized WHERE account = ?", [account])
        rows = con.execute(
            """
            SELECT txn_id, symbol, trade_date, side, quantity, price
            FROM us_transactions WHERE account = ?
            ORDER BY trade_date, CASE WHEN side = 'BUY' THEN 0 ELSE 1 END, txn_id
            """,
            [account],
        ).fetchall()

        books: dict[str, deque] = defaultdict(deque)
        open_lots, closed = [], []
        unallocated = 0.0

        for txn_id, symbol, trade_date, side, qty, price in rows:
            qty = float(qty)
            price = float(price)
            if side == "BUY":
                books[symbol].append(
                    {
                        "lot_id": f"{txn_id}:L",
                        "date": trade_date,
                        "qty": qty,
                        "remaining": qty,
                        "price": price,
                    }
                )
                continue

            left = qty
            while left > 1e-9 and books[symbol]:
                lot = books[symbol][0]
                matched = min(left, lot["remaining"])
                days = (trade_date - lot["date"]).days if lot["date"] else None
                term = "LONG" if days is not None and days >= LONG_TERM_DAYS else "SHORT"
                closed.append(
                    [
                        txn_id,
                        lot["lot_id"],
                        account,
                        symbol,
                        trade_date,
                        lot["date"],
                        matched,
                        lot["price"],
                        price,
                        (price - lot["price"]) * matched,
                        days,
                        term,
                    ]
                )
                lot["remaining"] -= matched
                left -= matched
                if lot["remaining"] <= 1e-9:
                    books[symbol].popleft()
            unallocated += max(left, 0)

        for symbol, book in books.items():
            for lot in book:
                if lot["remaining"] > 1e-9:
                    open_lots.append(
                        [
                            lot["lot_id"],
                            account,
                            symbol,
                            lot["date"],
                            lot["qty"],
                            lot["remaining"],
                            lot["price"],
                            "USD",
                        ]
                    )

        if open_lots:
            con.executemany(
                """
                INSERT OR REPLACE INTO us_lots
                    (lot_id, account, symbol, buy_date, quantity, remaining, price, currency)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                open_lots,
            )
        if closed:
            con.executemany(
                """
                INSERT OR REPLACE INTO us_realized
                    (sell_txn_id, lot_id, account, symbol, sell_date, buy_date, quantity,
                     buy_price, sell_price, pnl, holding_days, term)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                closed,
            )
    finally:
        con.close()

    return {
        "transactions": len(rows),
        "open_lots": len(open_lots),
        "closed_matches": len(closed),
        "unallocated_qty": round(unallocated, 6),
    }


def xirr(account: str | None = None) -> dict:
    con = init_db()
    try:
        sql = "SELECT trade_date, side, quantity, price FROM us_transactions"
        params: list = []
        if account:
            sql += " WHERE account = ?"
            params.append(account)
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()

    if not rows:
        raise ValueError("no US transactions — import an INDmoney trades report")

    flows = [
        (day, -float(qty) * float(price) if side == "BUY" else float(qty) * float(price))
        for day, side, qty, price in rows
    ]
    current = sum(row["value"] for row in indmoney.summary(account))
    flows.append((dt.date.today(), current))
    return {
        "xirr": compute_xirr(flows),
        "invested": sum(-amount for _, amount in flows[:-1] if amount < 0),
        "current": current,
        "transactions": len(rows),
    }


def lots(account: str | None = None) -> list[dict]:
    sql = """
        SELECT symbol, buy_date, quantity, remaining, price, currency
        FROM us_lots WHERE remaining > 1e-9
    """
    params: list = []
    if account:
        sql += " AND account = ?"
        params.append(account)
    sql += " ORDER BY symbol, buy_date"
    return query(sql, params).to_dicts()
