"""US congressional stock trades via the free Bargo API.

STOCK Act disclosures are legally delayed up to 45 days, so this is a slow
signal about positioning, not a real-time tip.
"""

from __future__ import annotations

import datetime as dt
import hashlib

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_URL = "https://bargo.ai/free-apis/congress/v1/trades/{ticker}"
_HEADERS = {"User-Agent": "sm-personal-research/0.1"}


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(ticker: str, limit: int = 100) -> list[dict]:
    with httpx.Client(timeout=45, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_URL.format(ticker=ticker.upper()), params={"limit": limit})
        response.raise_for_status()
        payload = response.json()
    return payload.get("trades") or []


def ingest(ticker: str, limit: int = 100) -> dict:
    trades = fetch(ticker, limit)
    rows = []
    for trade in trades:
        member = trade.get("member") or ""
        transaction_date = _date(trade.get("transaction_date"))
        if not member or transaction_date is None:
            continue
        side = "BUY" if str(trade.get("type", "")).lower().startswith("purch") else "SELL"
        seed = f"{ticker}|{member}|{transaction_date}|{trade.get('amount_range')}|{side}"
        rows.append(
            [
                "CG:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                ticker.upper(),
                member,
                trade.get("chamber") or "",
                side,
                trade.get("amount_low"),
                trade.get("amount_high"),
                transaction_date,
                _date(trade.get("disclosure_date")),
                trade.get("asset") or "",
                "bargo",
            ]
        )

    con = init_db()
    try:
        if rows:
            con.executemany(
                """
                INSERT OR REPLACE INTO congress_trades
                    (trade_id, ticker, member, chamber, side, amount_low, amount_high,
                     transaction_date, disclosure_date, asset, source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
    finally:
        con.close()

    return {"ticker": ticker.upper(), "rows": len(rows)}
