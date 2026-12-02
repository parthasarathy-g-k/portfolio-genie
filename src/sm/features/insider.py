"""Insider/promoter activity summary.

Conviction comes from open-market or promoter purchases, not ESOP grants.
"""

from __future__ import annotations

import datetime as dt

from ..db import query

EXCLUDE_MODES = {"esop", "gift", "off market"}


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def summarize(symbol: str, days: int = 365) -> dict:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT person, category, trade_date, mode, side, quantity, value
        FROM insider_trades
        WHERE upper(symbol) = ? AND trade_date >= ?
        ORDER BY trade_date DESC
        """,
        [symbol.upper(), cutoff],
    )
    if frame.is_empty():
        # Distinguish "nothing filed" from "nothing recent": some symbols' only
        # disclosures are 2018-2020 off-market transfers, which is not the
        # same statement.
        older = query(
            "SELECT max(trade_date) AS last FROM insider_trades WHERE upper(symbol) = ?",
            [symbol.upper()],
        )
        last = older.to_dicts()[0]["last"] if not older.is_empty() else None
        return {
            "symbol": symbol.upper(),
            "score": None,
            "label": (f"no disclosures in {days} days (last {last})" if last else "no disclosures"),
            "buys": 0,
            "sells": 0,
            "net_value": 0.0,
            "promoter_buys": 0,
            "promoter_sells": 0,
            "cluster": False,
            "trades": [],
        }

    rows = frame.to_dicts()
    buys = [row for row in rows if row["side"] == "BUY"]
    sells = [row for row in rows if row["side"] == "SELL"]
    promoter = [row for row in rows if "promoter" in (row["category"] or "").lower()]
    promoter_buys = [row for row in promoter if row["side"] == "BUY"]
    promoter_sells = [row for row in promoter if row["side"] == "SELL"]
    market_buys = [row for row in buys if (row["mode"] or "").lower() not in EXCLUDE_MODES]

    net_value = sum(row["value"] or 0 for row in buys) - sum(row["value"] or 0 for row in sells)

    score = 50.0
    if promoter_buys:
        score += 20.0
    if market_buys:
        score += 10.0
    if promoter_sells:
        score -= 20.0
    if net_value > 0:
        score += 5.0
    elif net_value < 0:
        score -= 5.0
    score = _clip(score)

    label = (
        "promoter/insider buying"
        if score >= 65
        else "insider selling"
        if score <= 35
        else "neutral"
    )
    cluster = len({row["person"] for row in promoter_buys}) >= 2

    return {
        "symbol": symbol.upper(),
        "score": round(score, 1),
        "label": label,
        "buys": len(buys),
        "sells": len(sells),
        "net_value": net_value,
        "promoter_buys": len(promoter_buys),
        "promoter_sells": len(promoter_sells),
        "cluster": cluster,
        "trades": rows[:10],
    }
