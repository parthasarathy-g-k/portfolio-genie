"""Nifty PCR from the working option-chain-v3 endpoint.

Participant-wise OI is not retrievable from this feed; it is left null rather
than approximated.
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


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch_pcr(symbol: str = "NIFTY") -> dict:
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        info = client.get(
            "https://www.nseindia.com/api/option-chain-contract-info",
            params={"symbol": symbol},
        )
        info.raise_for_status()
        expiries = info.json().get("expiryDates") or []
        if not expiries:
            raise ValueError(f"no expiries for {symbol}")
        expiry = expiries[0]

        chain = client.get(
            "https://www.nseindia.com/api/option-chain-v3",
            params={"type": "Indices", "symbol": symbol, "expiry": expiry},
        )
        chain.raise_for_status()
        records = (chain.json().get("records") or {}).get("data") or []

    puts = sum((row.get("PE") or {}).get("openInterest") or 0 for row in records)
    calls = sum((row.get("CE") or {}).get("openInterest") or 0 for row in records)
    if not calls:
        raise ValueError("call OI is zero; cannot compute PCR")
    return {
        "symbol": symbol.upper(),
        "expiry": expiry,
        "put_oi": float(puts),
        "call_oi": float(calls),
        "pcr": float(puts / calls),
        "as_of": dt.date.today(),
    }


def ingest(symbol: str = "NIFTY") -> dict:
    result = fetch_pcr(symbol)
    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO market_positioning
                (as_of, symbol, expiry, put_oi, call_oi, pcr, source)
            VALUES (?,?,?,?,?,?,?)
            """,
            [
                result["as_of"],
                result["symbol"],
                result["expiry"],
                result["put_oi"],
                result["call_oi"],
                result["pcr"],
                "nse_option_chain",
            ],
        )
    finally:
        con.close()
    return result
