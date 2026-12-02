"""Probe regime inputs: Nifty constituents, India VIX, index history."""

from __future__ import annotations

import httpx
import yfinance as yf

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=45) as client:
    response = client.get("https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050")
    print("constituents:", response.status_code, len(response.text))
    try:
        payload = response.json()
        rows = payload.get("data") or []
        print("rows:", len(rows))
        print("keys:", sorted(rows[0]) if rows else None)
        symbols = [r.get("symbol") for r in rows if r.get("symbol") != "NIFTY 50"]
        print("symbols:", symbols[:12], "...", len(symbols))
    except Exception as exc:  # noqa: BLE001
        print("parse error:", exc)
        print(response.text[:300])

for ticker in ("^NSEI", "^INDIAVIX", "^INDIAVIX.NS"):
    frame = yf.download(ticker, period="1y", progress=False, auto_adjust=False)
    print(ticker, "rows:", len(frame))
    if not frame.empty:
        print(frame.tail(2)[["Close"]])
