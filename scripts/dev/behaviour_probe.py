"""Probe NSE bulk/block and insider endpoints."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

URLS = [
    "https://www.nseindia.com/api/bulk-deal-data",
    "https://www.nseindia.com/api/block-deal-data",
    "https://www.nseindia.com/api/corporates-pit",
    "https://www.nseindia.com/api/corporate-shareholding?symbol=EXAMPLE",
    "https://www.nseindia.com/api/snapshot-market-turnover",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    for url in URLS:
        try:
            response = client.get(url)
            print("\n", response.status_code, len(response.text), url)
            print(response.text[:450].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nERR", url, exc)
