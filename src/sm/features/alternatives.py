"""Alternative dimensions: government support, smart money, future themes.

These are context signals. None of them has been validated as a return
predictor, so they are displayed and deliberately excluded from allocation.
"""

from __future__ import annotations

import datetime as dt

from ..db import query


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def policy_summary(symbol: str, days: int = 730) -> dict:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT scheme, event_type, amount, currency, event_date, note, source_url
        FROM policy_events
        WHERE upper(symbol) = ? AND event_date >= ?
        ORDER BY event_date DESC
        """,
        [symbol.upper(), cutoff],
    )
    if frame.is_empty():
        return {"score": None, "label": "no policy events", "count": 0, "total": 0.0, "events": []}

    rows = frame.to_dicts()
    count = len(rows)
    total = sum(row["amount"] or 0 for row in rows)
    latest = rows[0]["event_date"]
    recency = 10 if latest and (dt.date.today() - latest).days <= 180 else 0
    score = _clip(35 + 8 * min(count, 5) + recency)
    label = "strong support" if score >= 70 else "some support" if score >= 50 else "limited"
    return {
        "score": round(score, 1),
        "label": label,
        "count": count,
        "total": total,
        "events": rows[:8],
    }


def govt_summary(symbol: str, years: int = 3) -> dict:
    cutoff = dt.date.today() - dt.timedelta(days=365 * years)
    frame = query(
        """
        SELECT agency, amount, start_date, description, source
        FROM govt_awards
        WHERE upper(symbol) = ? AND (start_date IS NULL OR start_date >= ?)
        ORDER BY amount DESC
        """,
        [symbol.upper(), cutoff],
    )
    if frame.is_empty():
        return {"score": None, "label": "no awards", "count": 0, "total": 0.0, "awards": []}

    rows = frame.to_dicts()
    count = len(rows)
    total = sum(row["amount"] or 0 for row in rows)
    if total > 1e9:
        bonus = 15
    elif total > 1e8:
        bonus = 8
    else:
        bonus = 0
    score = _clip(35 + 6 * min(count, 8) + bonus)
    label = "major contractor" if score >= 70 else "some awards" if score >= 50 else "minor"
    return {
        "score": round(score, 1),
        "label": label,
        "count": count,
        "total": total,
        "awards": rows[:8],
    }


def congress_summary(ticker: str, days: int = 365) -> dict:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT member, chamber, side, amount_low, amount_high, transaction_date, disclosure_date
        FROM congress_trades
        WHERE upper(ticker) = ? AND transaction_date >= ?
        ORDER BY transaction_date DESC
        """,
        [ticker.upper(), cutoff],
    )
    if frame.is_empty():
        return {
            "score": None,
            "label": "no disclosures",
            "buys": 0,
            "sells": 0,
            "net": 0.0,
            "members": 0,
            "trades": [],
        }

    rows = frame.to_dicts()
    buys = [row for row in rows if row["side"] == "BUY"]
    sells = [row for row in rows if row["side"] == "SELL"]
    members = len({row["member"] for row in rows})

    def mid(row: dict) -> float:
        low = row["amount_low"] or 0
        high = row["amount_high"] or low
        return (low + high) / 2

    net = sum(mid(row) for row in buys) - sum(mid(row) for row in sells)
    score = _clip(
        50 + 8 * (len(buys) - len(sells)) + (8 if members >= 3 and len(buys) > len(sells) else 0)
    )
    label = "net buying" if score >= 65 else "net selling" if score <= 35 else "mixed"
    return {
        "score": round(score, 1),
        "label": label,
        "buys": len(buys),
        "sells": len(sells),
        "net": net,
        "members": members,
        "trades": rows[:8],
    }


def india_smart_money(symbol: str, days: int = 730) -> dict:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT holder, holder_type, event_type, amount, currency, event_date, note, source_url
        FROM smart_money_events
        WHERE upper(symbol) = ? AND event_date >= ?
        ORDER BY event_date DESC
        """,
        [symbol.upper(), cutoff],
    )
    if frame.is_empty():
        return {"score": None, "label": "no disclosures", "count": 0, "events": []}

    rows = frame.to_dicts()
    buys = [
        row
        for row in rows
        if "buy" in (row["event_type"] or "").lower() or "up" in (row["event_type"] or "").lower()
    ]
    sells = [
        row
        for row in rows
        if "sell" in (row["event_type"] or "").lower()
        or "down" in (row["event_type"] or "").lower()
    ]
    holders = len({row["holder"] for row in rows})
    score = _clip(
        50 + 10 * (len(buys) - len(sells)) + (8 if holders >= 2 and len(buys) > len(sells) else 0)
    )
    label = "accumulation" if score >= 65 else "distribution" if score <= 35 else "mixed"
    return {
        "score": round(score, 1),
        "label": label,
        "count": len(rows),
        "events": rows[:8],
    }


def theme_summary(symbol: str) -> dict:
    frame = query(
        """
        SELECT theme, exposure, rationale, source
        FROM themes WHERE upper(symbol) = ?
        ORDER BY exposure DESC
        """,
        [symbol.upper()],
    )
    if frame.is_empty():
        return {"score": None, "themes": []}
    rows = frame.to_dicts()
    top = rows[0]
    return {
        "score": round(100 * top["exposure"], 1),
        "themes": rows,
    }


def macro_context(
    dimension: str | None = None,
    country: str | None = None,
    symbol: str | None = None,
    days: int = 365,
    limit: int = 100,
) -> list[dict]:
    """Imported top-down context rows. Read-only; never feeds allocation."""
    cutoff = dt.date.today() - dt.timedelta(days=days)
    sql = """
        SELECT event_date, dimension, country, series, event_type, value, unit,
               stance, symbol, theme, note, source_url
        FROM macro_events
        WHERE event_date >= ?
    """
    params: list = [cutoff]
    if dimension:
        sql += " AND lower(dimension) = ?"
        params.append(dimension.lower())
    if country:
        sql += " AND upper(country) = ?"
        params.append(country.upper())
    if symbol:
        sql += " AND (';' || replace(replace(upper(symbol), ',', ';'), ' ', '') || ';') LIKE ?"
        params.append(f"%;{symbol.upper().strip()};%")
    sql += " ORDER BY event_date DESC, dimension LIMIT ?"
    params.append(limit)
    return query(sql, params).to_dicts()


def format_value(value: float | None, unit: str | None) -> str:
    """Console formatting for mixed macro units, including date-encoded terms."""
    if value is None:
        return "-"
    if unit == "date":
        raw = str(int(value))
        if len(raw) == 8 and raw.isdigit():
            return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        return raw
    text = f"{value:,.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {unit}".strip() if unit else text


def macro_context_summary(days: int = 365) -> list[dict]:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT dimension,
               count(*) AS events,
               max(event_date) AS latest,
               count(DISTINCT country) AS countries
        FROM macro_events
        WHERE event_date >= ?
        GROUP BY dimension
        ORDER BY events DESC
        """,
        [cutoff],
    )
    return frame.to_dicts() if not frame.is_empty() else []


def startup_deals(sector: str | None = None, limit: int = 15) -> list[dict]:
    sql = "SELECT * FROM startup_deals"
    params: list = []
    if sector:
        sql += " WHERE lower(sector) LIKE ?"
        params.append(f"%{sector.lower()}%")
    sql += " ORDER BY deal_date DESC LIMIT ?"
    params.append(limit)
    return query(sql, params).to_dicts()


def theme_universe() -> list[dict]:
    frame = query(
        """
        SELECT theme, count(*) AS companies, round(avg(exposure), 2) AS avg_exposure
        FROM themes GROUP BY theme ORDER BY companies DESC
        """
    )
    return frame.to_dicts() if not frame.is_empty() else []
