"""NSE bulk and block deals, via the working historicalOR endpoint."""

from __future__ import annotations

import datetime as dt
import hashlib

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_URL = "https://www.nseindia.com/api/historicalOR/bulk-block-short-deals"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(option_type: str, start: dt.date, end: dt.date) -> list[dict]:
    params = {
        "optionType": option_type,
        "from": start.strftime("%d-%m-%Y"),
        "to": end.strftime("%d-%m-%Y"),
    }
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    return payload.get("data") or []


def ingest(days: int = 30) -> dict:
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    rows = []
    counts = {}

    for option_type, label in (("bulk_deals", "bulk"), ("block_deals", "block")):
        data = fetch(option_type, start, end)
        counts[label] = len(data)
        for item in data:
            symbol = (item.get("BD_SYMBOL") or "").strip().upper()
            client = (item.get("BD_CLIENT_NAME") or "").strip()
            day = _date(item.get("BD_DT_DATE"))
            side = (item.get("BD_BUY_SELL") or "").strip().lower()
            qty = float(item.get("BD_QTY_TRD") or 0)
            price = float(item.get("BD_TP_WATP") or 0)
            if not symbol or not client or day is None or side not in {"buy", "sell"}:
                continue
            seed = f"{label}|{symbol}|{client}|{day}|{side}|{qty}"
            rows.append(
                [
                    "BB:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                    "IN",
                    symbol,
                    client,
                    "institution",
                    f"{label}_{side}",
                    qty * price / 1e7,
                    "INR",
                    day,
                    f"{label} deal {qty:,.0f} sh @ {price:,.2f}",
                    _URL,
                ]
            )

    con = init_db()
    try:
        if rows:
            con.executemany(
                """
                INSERT OR REPLACE INTO smart_money_events
                    (event_id, country, symbol, holder, holder_type, event_type,
                     amount, currency, event_date, note, source_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
    finally:
        con.close()

    return {"rows": len(rows), "bulk": counts.get("bulk", 0), "block": counts.get("block", 0)}
