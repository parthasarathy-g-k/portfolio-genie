"""FII/DII cash-market activity from NSE.

The public endpoint publishes only the latest session, so the warehouse
accumulates history one day at a time. Scores stay neutral until there is
enough history to normalise against.
"""

from __future__ import annotations

import datetime as dt

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_URL = "https://www.nseindia.com/api/fiidiiTradeReact"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}


def _date(value: str) -> dt.date | None:
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch() -> list[dict]:
    with httpx.Client(timeout=45, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_URL)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list) or not payload:
        raise RuntimeError(f"unexpected FII/DII payload: {payload}")
    return payload


def ingest() -> dict:
    payload = fetch()
    rows = []
    for item in payload:
        day = _date(str(item.get("date") or ""))
        category = (item.get("category") or "").strip()
        if not day or not category:
            continue
        try:
            rows.append(
                [
                    day,
                    category,
                    float(item.get("buyValue") or 0),
                    float(item.get("sellValue") or 0),
                    float(item.get("netValue") or 0),
                    "nse",
                ]
            )
        except ValueError:
            continue
    if not rows:
        raise RuntimeError("no parsable FII/DII rows")

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO flows_daily
                (trade_date, category, buy_value, sell_value, net_value, source)
            VALUES (?,?,?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()

    return {"rows": len(rows), "date": max(row[0] for row in rows)}
