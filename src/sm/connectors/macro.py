"""Global macro series via yfinance. Free, no key.

US 10-year yield, dollar index, Brent crude, USD/INR. These are the four
external prices that most reliably transmit into Indian equities.
"""

from __future__ import annotations

import datetime as dt
import math

import yfinance as yf

from ..db import init_db

SERIES = {
    "US10Y": "^TNX",
    "DXY": "DX-Y.NYB",
    "BRENT": "BZ=F",
    "USDINR": "INR=X",
}


def _float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def ingest(period: str = "2y") -> dict:
    tickers = list(SERIES.values())
    data = yf.download(
        tickers,
        period=period,
        group_by="ticker",
        threads=True,
        progress=False,
        auto_adjust=False,
    )
    if data is None or data.empty:
        raise ValueError("yfinance returned no macro data")

    multi = getattr(data.columns, "nlevels", 1) > 1
    rows = []
    counts: dict[str, int] = {}

    for name, ticker in SERIES.items():
        frame = data[ticker] if multi else data
        if frame is None or frame.empty:
            continue
        frame = frame.rename(columns=str.lower)
        frame = frame.dropna(subset=["close"])
        for index, row in frame.iterrows():
            day = index.date() if hasattr(index, "date") else dt.date.fromisoformat(str(index)[:10])
            value = _float(row.get("close"))
            if value is None:
                continue
            rows.append([name, day, value, "yfinance"])
        counts[name] = len(frame)

    if not rows:
        raise ValueError("no usable macro rows")

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO macro_daily (series, trade_date, value, source)
            VALUES (?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()

    return {"rows": len(rows), "series": counts}
