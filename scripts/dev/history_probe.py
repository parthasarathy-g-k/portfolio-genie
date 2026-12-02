"""Probe NSE historical price API for one symbol."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    response = client.get(
        "https://www.nseindia.com/api/historical/cm/equity",
        params={
            "symbol": "EXAMPLE",
            "series": '["EQ"]',
            "from": "27-11-2025",
            "to": "27-11-2026",
        },
    )
    print("status:", response.status_code, "bytes:", len(response.content))
    print(response.text[:1200])
