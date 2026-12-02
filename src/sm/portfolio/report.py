"""Position table with unrealised P&L and tax-term split."""

from __future__ import annotations

from ..db import query


def positions(account: str | None = None):
    where = "WHERE l.remaining > 1e-9"
    params: list = []
    if account:
        where += " AND l.account = ?"
        params.append(account)

    sql = f"""
        WITH latest AS (
          SELECT p.isin, p.symbol, p.close AS ltp, p.trade_date
          FROM prices_daily p
          JOIN (SELECT isin, max(trade_date) AS md FROM prices_daily GROUP BY isin) m
            ON p.isin = m.isin AND p.trade_date = m.md
        )
        SELECT
          l.isin,
          any_value(l.symbol)                                                   AS symbol,
          round(sum(l.remaining), 2)                                            AS qty,
          round(sum(l.remaining * l.price) / nullif(sum(l.remaining), 0), 2)    AS avg_cost,
          any_value(x.ltp)                                                      AS ltp,
          round(sum(l.remaining * l.price), 2)                                  AS invested,
          round(sum(l.remaining * coalesce(x.ltp, l.price)), 2)                 AS value,
          round(sum(l.remaining * (coalesce(x.ltp, l.price) - l.price)), 2)     AS pnl,
          round(
            100 * sum(l.remaining * (coalesce(x.ltp, l.price) - l.price))
            / nullif(sum(l.remaining * l.price), 0), 2
          )                                                                     AS pnl_pct,
          round(sum(CASE
                      WHEN l.term = 'LONG'
                        OR (l.term IS NULL AND l.buy_date IS NOT NULL
                            AND date_diff('day', l.buy_date, current_date) >= 365)
                      THEN l.remaining ELSE 0 END), 2)                          AS long_term_qty,
          round(sum(CASE
                      WHEN l.term = 'SHORT'
                        OR (l.term IS NULL AND l.buy_date IS NOT NULL
                            AND date_diff('day', l.buy_date, current_date) < 365)
                      THEN l.remaining ELSE 0 END), 2)                          AS short_term_qty,
          round(sum(CASE WHEN l.term IS NULL AND l.buy_date IS NULL
                         THEN l.remaining ELSE 0 END), 2)                       AS unknown_qty
        FROM lots l
        LEFT JOIN latest x ON x.symbol = l.symbol OR x.isin = l.isin
        {where}
        GROUP BY l.isin
        ORDER BY value DESC
    """
    return query(sql, params)
