"""Insider / promoter (PIT) disclosures from NSE.

Equity shares only. ADR/GDR, ESOP and off-market transfers are stored with
their mode so the summary can distinguish conviction buys from compensation.
"""

from __future__ import annotations

import datetime as dt

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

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


def _number(value) -> float:
    if value is None:
        return 0.0
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return 0.0


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(symbol: str) -> list[dict]:
    url = f"https://www.nseindia.com/api/corporates-pit?symbol={symbol.upper()}"
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
    return payload.get("data") or []


def parse(rows: list[dict], symbol: str) -> list[list]:
    parsed = []
    for row in rows:
        security = (row.get("secType") or "").lower()
        if "equity" not in security:
            continue

        buy_qty = _number(row.get("buyQuantity"))
        sell_qty = _number(row.get("sellquantity"))
        buy_value = _number(row.get("buyValue"))
        sell_value = _number(row.get("sellValue"))
        acquired = _number(row.get("secAcq"))
        transaction = (row.get("tdpTransactionType") or "").strip().lower()
        mode = (row.get("acqMode") or "").strip().lower()

        if transaction in {"buy", "sell"}:
            side = transaction.upper()
        elif sell_qty > 0 or sell_value > 0 or "sale" in mode or "sell" in mode:
            side = "SELL"
        elif (
            buy_qty > 0
            or buy_value > 0
            or "purchase" in mode
            or "buy" in mode
            or "esop" in mode
            or "allot" in mode
            or acquired > 0
        ):
            side = "BUY"
        else:
            continue

        if side == "SELL":
            quantity = sell_qty or acquired
            value = sell_value or _number(row.get("secVal"))
        else:
            quantity = buy_qty or acquired
            value = buy_value or _number(row.get("secVal"))

        trade_date = _date(row.get("acqfromDt")) or _date(row.get("date"))
        if trade_date is None:
            continue

        parsed.append(
            [
                f"{row.get('pid')}:{row.get('did')}",
                symbol.upper(),
                (row.get("company") or "").strip(),
                (row.get("acqName") or "").strip(),
                (row.get("personCategory") or "").strip(),
                trade_date,
                _date(row.get("intimDt")),
                (row.get("acqMode") or "").strip(),
                side,
                quantity,
                value,
                (row.get("secType") or "").strip(),
                (row.get("remarks") or "").strip()[:200],
            ]
        )
    return parsed


def ingest(symbol: str) -> dict:
    rows = parse(fetch(symbol), symbol)
    if not rows:
        return {"symbol": symbol.upper(), "rows": 0}

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO insider_trades
                (trade_id, symbol, company, person, category, trade_date, intimated,
                 mode, side, quantity, value, security_type, remarks)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()

    return {"symbol": symbol.upper(), "rows": len(rows)}
