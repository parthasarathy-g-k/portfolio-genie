"""Cash balance for net worth and deployment."""

from __future__ import annotations

import datetime as dt

from ..db import init_db, query


def set_cash(amount: float, account: str = "main") -> None:
    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO cash_balances (account, amount, currency, as_of)
            VALUES (?,?,?,?)
            """,
            [account, amount, "INR", dt.date.today()],
        )
    finally:
        con.close()


def total() -> float:
    frame = query("SELECT coalesce(sum(amount), 0) AS cash FROM cash_balances")
    if frame.is_empty():
        return 0.0
    return float(frame.row(0)[0] or 0.0)
