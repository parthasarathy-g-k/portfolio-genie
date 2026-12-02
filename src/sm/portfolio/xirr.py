"""Money-weighted return. Bisection, no external dependencies.

XIRR is the only return number that answers "what did MY money actually earn",
because it accounts for timing and size of every cashflow.
"""

from __future__ import annotations

import datetime as dt

Flow = tuple[dt.date, float]


def npv(rate: float, flows: list[Flow]) -> float:
    start = flows[0][0]
    return sum(amount / (1.0 + rate) ** ((day - start).days / 365.0) for day, amount in flows)


def xirr(flows: list[Flow], tol: float = 1e-9, max_iter: int = 300) -> float | None:
    """Annualised return, or None when no sign change exists."""
    if len(flows) < 2:
        return None
    flows = sorted(flows)
    if all(a >= 0 for _, a in flows) or all(a <= 0 for _, a in flows):
        return None

    low, high = -0.9999, 10.0
    f_low, f_high = npv(low, flows), npv(high, flows)
    if f_low * f_high > 0:
        high = 100.0
        f_high = npv(high, flows)
        if f_low * f_high > 0:
            return None

    for _ in range(max_iter):
        mid = (low + high) / 2.0
        f_mid = npv(mid, flows)
        if abs(f_mid) < tol or (high - low) / 2.0 < tol:
            return mid
        if f_low * f_mid < 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid
    return (low + high) / 2.0


def cashflows_from_db(con, account: str | None = None) -> list[Flow]:
    """Buys negative, sells positive, current market value positive today."""
    sql = "SELECT trade_date, side, quantity, price FROM transactions ORDER BY trade_date"
    params: list = []
    if account:
        sql += " WHERE account = ?"
        params.append(account)
    flows: list[Flow] = []
    for day, side, qty, price in con.execute(sql, params).fetchall():
        amount = float(qty) * float(price)
        flows.append((day, -amount if side == "BUY" else amount))

    div_sql = "SELECT ex_date, gross_amount FROM dividends"
    if account:
        div_sql += " WHERE account = ?"
    for day, amount in con.execute(div_sql, params).fetchall():
        flows.append((day, float(amount)))

    value_sql = """
        SELECT sum(l.remaining * coalesce(x.close, l.price))
        FROM lots l
        LEFT JOIN (
          SELECT p.isin, p.symbol, p.close
          FROM prices_daily p
          JOIN (SELECT isin, max(trade_date) md FROM prices_daily GROUP BY isin) m
            ON p.isin = m.isin AND p.trade_date = m.md
        ) x ON x.symbol = l.symbol OR x.isin = l.isin
        WHERE l.remaining > 1e-9
    """
    if account:
        value_sql += " AND l.account = ?"
    value = con.execute(value_sql, params).fetchone()[0]
    if value:
        flows.append((dt.date.today(), float(value)))
    return flows
