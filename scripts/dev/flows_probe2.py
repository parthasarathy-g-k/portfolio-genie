"""Probe current NSE option-chain and participant-OI variants."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

URLS = [
    "https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol=NIFTY",
    "https://www.nseindia.com/api/option-chain-equities?symbol=EXAMPLE",
    "https://www.nseindia.com/api/participant-wise-open-interest?date=27-Nov-2026",
    "https://www.nseindia.com/api/live-analysis-participant-wise-open-interest?date=27-Nov-2026",
    "https://www.nseindia.com/api/participant-wise-trading-activity",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    for url in URLS:
        try:
            response = client.get(url)
            print("\n", response.status_code, len(response.text), url)
            print(response.text[:350].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nERR", url, exc)
