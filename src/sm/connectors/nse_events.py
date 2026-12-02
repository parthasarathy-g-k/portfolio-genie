"""NSE corporate announcements and the board-meeting calendar.

Both are public JSON endpoints the NSE website calls. No key, no cookie.
Announcements are fetched per symbol on demand: the market-wide range is roughly
300 rows a day, which is wasteful when we only study names we hold or watch.
"""

from __future__ import annotations

import datetime as dt
import re

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_ANNOUNCEMENTS = "https://www.nseindia.com/api/corporate-announcements"
_CALENDAR = "https://www.nseindia.com/api/event-calendar"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

# Ordered: first match wins.
_CATEGORIES = (
    ("order", ("order", "contract")),
    ("earnings", ("financial result", "results")),
    ("dividend", ("dividend",)),
    ("fundraise", ("fund rais", "allotment", "qip", "rights issue", "preferential")),
    ("credit", ("credit rating",)),
    ("mna", ("acquisition", "merger", "amalgamation", "demerger")),
    ("board", ("board meeting",)),
    ("governance", ("resignation", "appointment", "change in director")),
)


def category_for(desc: str | None) -> str:
    text = (desc or "").lower()
    for category, keywords in _CATEGORIES:
        if any(word in text for word in keywords):
            return category
    return "corporate"


def slug(text: str | None, fallback: str = "event") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return cleaned[:60] or fallback


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def _get(url: str, params: dict) -> list[dict]:
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    if isinstance(payload, list):
        return payload
    return payload.get("data") or []


def fetch_announcements(symbol: str, days: int = 180) -> list[dict]:
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    rows = _get(
        _ANNOUNCEMENTS,
        {
            "index": "equities",
            "from_date": start.strftime("%d-%m-%Y"),
            "to_date": end.strftime("%d-%m-%Y"),
            "symbol": symbol.upper(),
        },
    )
    parsed = []
    for row in rows:
        day = _date(row.get("an_dt"))
        if day is None:
            continue
        desc = (row.get("desc") or "Announcement").strip()
        parsed.append(
            {
                "event_id": f"ann:{row.get('seq_id')}",
                "event_date": day,
                "symbol": (row.get("symbol") or symbol).upper(),
                "company": row.get("sm_name"),
                "category": category_for(desc),
                "event_type": slug(desc, "announcement"),
                "title": desc,
                "detail": row.get("attchmntText"),
                "source_url": row.get("attchmntFile"),
            }
        )
    return parsed


def fetch_calendar(days: int = 60) -> list[dict]:
    start = dt.date.today()
    end = start + dt.timedelta(days=days)
    rows = _get(
        _CALENDAR,
        {
            "index": "equities",
            "from_date": start.strftime("%d-%m-%Y"),
            "to_date": end.strftime("%d-%m-%Y"),
        },
    )
    parsed = []
    for row in rows:
        day = _date(row.get("date"))
        symbol = (row.get("symbol") or "").upper()
        if day is None or not symbol:
            continue
        purpose = (row.get("purpose") or "Board meeting").strip()
        parsed.append(
            {
                "event_id": f"cal:{symbol}:{day.isoformat()}:{slug(purpose)[:24]}",
                "event_date": day,
                "symbol": symbol,
                "company": row.get("company"),
                "category": "board",
                "event_type": "board_meeting",
                "title": purpose,
                "detail": row.get("bm_desc"),
                "source_url": None,
            }
        )
    return parsed


def _store(rows: list[dict], market: str = "IN", source: str = "nse") -> int:
    if not rows:
        return 0
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO events
                (event_id, event_date, known_at, scope, market, symbol, sector,
                 category, event_type, title, detail, expectation, source,
                 source_url, cluster_key)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                [
                    row["event_id"],
                    row["event_date"],
                    row["event_date"],
                    "symbol",
                    market,
                    row["symbol"],
                    None,
                    row["category"],
                    row["event_type"],
                    (row["title"] or "")[:400],
                    row.get("detail"),
                    None,
                    source,
                    row.get("source_url"),
                    f"{row['category']}|{row['event_date']}",
                ]
                for row in rows
            ],
        )
    finally:
        con.close()
    return len(rows)


def ingest_announcements(symbol: str, days: int = 180) -> dict:
    rows = fetch_announcements(symbol, days)
    return {
        "symbol": symbol.upper(),
        "rows": _store(rows),
        "found": len(rows),
        "categories": sorted({row["category"] for row in rows}),
    }


def ingest_calendar(days: int = 60) -> dict:
    rows = fetch_calendar(days)
    return {"rows": _store(rows), "found": len(rows), "window_days": days}
