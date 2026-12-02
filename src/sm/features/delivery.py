"""Delivery-percentage trend.

Delivery is the part of volume that actually changes ownership. Rising delivery
on a flat or falling price suggests absorption; falling delivery during a rally
suggests distribution.
"""

from __future__ import annotations

from statistics import mean

from ..db import query


def classify(delivery_trend: float, price_change: float) -> str:
    if delivery_trend >= 2 and price_change > 0:
        return "accumulation"
    if delivery_trend >= 2 and price_change <= 0:
        return "absorption"
    if delivery_trend <= -2 and price_change > 0:
        return "distribution"
    return "neutral"


def summarize(symbol: str, short: int = 20, long: int = 60) -> dict:
    frame = query(
        """
        SELECT trade_date, close, delivery_pct
        FROM prices_daily
        WHERE upper(symbol) = ? AND delivery_pct IS NOT NULL
        ORDER BY trade_date
        """,
        [symbol.upper()],
    )
    if frame.is_empty() or frame.height < short + 5:
        return {
            "symbol": symbol.upper(),
            "signal": "insufficient data",
            "delivery_short": None,
            "delivery_long": None,
            "trend": None,
            "price_change": None,
            "days": frame.height,
        }

    rows = frame.to_dicts()
    delivery = [float(row["delivery_pct"]) for row in rows]
    closes = [float(row["close"]) for row in rows if row["close"] is not None]

    short_avg = mean(delivery[-short:])
    long_avg = mean(delivery[-long:-short]) if len(delivery) > short else short_avg
    trend = short_avg - long_avg
    price_change = closes[-1] / closes[-short - 1] - 1.0 if len(closes) > short else 0.0

    return {
        "symbol": symbol.upper(),
        "signal": classify(trend, price_change),
        "delivery_short": short_avg,
        "delivery_long": long_avg,
        "trend": trend,
        "price_change": price_change,
        "days": len(delivery),
    }
