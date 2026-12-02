"""Probe parameterised NSE insider/shareholding endpoints."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

URLS = [
    "https://www.nseindia.com/api/corporates-pit?index=equities&from_date=01-11-2026&to_date=27-11-2026",
    "https://www.nseindia.com/api/corporates-pit?symbol=EXAMPLE",
    "https://www.nseindia.com/api/corporate-share-holdings?index=equities&symbol=EXAMPLE",
    "https://www.nseindia.com/api/corporate-shareholding?index=equities&symbol=EXAMPLE",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    for url in URLS:
        try:
            response = client.get(url)
            print("\n", response.status_code, len(response.text), url)
            print(response.text[:500].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nERR", url, exc)
