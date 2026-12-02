"""US federal contracts and grants via the free USAspending API."""

from __future__ import annotations

import datetime as dt
import hashlib

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(recipient: str, years: int = 3, limit: int = 100) -> list[dict]:
    start = (dt.date.today() - dt.timedelta(days=365 * years)).isoformat()
    body = {
        "filters": {
            "recipient_search_text": [recipient],
            # Contracts only: mixing contract and grant codes in one call is
            # rejected by the API (422).
            "award_type_codes": ["A", "B", "C", "D"],
            "time_period": [{"start_date": start, "end_date": dt.date.today().isoformat()}],
        },
        "fields": [
            "Award ID",
            "Recipient Name",
            "Award Amount",
            "Awarding Agency",
            "Start Date",
            "Description",
        ],
        "page": 1,
        "limit": limit,
        "sort": "Award Amount",
        "order": "desc",
        "subawards": False,
    }
    with httpx.Client(timeout=60) as client:
        response = client.post(_URL, json=body)
        response.raise_for_status()
        payload = response.json()
    return payload.get("results") or []


def ingest(symbol: str, recipient: str, years: int = 3, limit: int = 100) -> dict:
    results = fetch(recipient, years, limit)
    rows = []
    for row in results:
        award_id = str(row.get("Award ID") or "")
        if not award_id:
            continue
        seed = f"{symbol}|{award_id}"
        rows.append(
            [
                "US:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                "US",
                symbol.upper(),
                row.get("Recipient Name") or "",
                row.get("Awarding Agency") or "",
                row.get("Award Amount"),
                _date(row.get("Start Date")),
                (row.get("Description") or "")[:500],
                "usaspending",
            ]
        )

    con = init_db()
    try:
        if rows:
            con.executemany(
                """
                INSERT OR REPLACE INTO govt_awards
                    (award_id, country, symbol, recipient, agency, amount,
                     start_date, description, source)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
    finally:
        con.close()

    return {"symbol": symbol.upper(), "rows": len(rows)}
