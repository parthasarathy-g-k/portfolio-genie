"""Find an NSE endpoint that lists one symbol's annual XBRL filings."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

URLS = [
    "https://www.nseindia.com/api/corporates-financial-results?index=equities&period=Annual&symbol=EXAMPLE",
    "https://www.nseindia.com/api/corporates-financial-results?period=Annual&symbol=EXAMPLE",
    "https://www.nseindia.com/api/corporates-financial-results?index=equities&period=Annual&from_date=01-01-2019&to_date=31-12-2026",
    "https://www.nseindia.com/api/corporates-financial-results?index=equities&period=Quarterly&symbol=EXAMPLE",
    "https://www.nseindia.com/api/annual-reports?symbol=EXAMPLE",
    "https://www.nseindia.com/api/company-info?symbol=EXAMPLE",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=45) as client:
    for url in URLS:
        try:
            response = client.get(url)
            print("\n", response.status_code, len(response.text), url)
            try:
                payload = response.json()
            except Exception:  # noqa: BLE001
                print(response.text[:200])
                continue
            if isinstance(payload, list):
                print("list length:", len(payload))
                if payload:
                    print("symbols:", sorted({str(row.get("symbol")) for row in payload})[:12])
                    print("keys:", sorted(payload[0])[:20])
            elif isinstance(payload, dict):
                print("keys:", sorted(payload)[:25])
            print(response.text[:400].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nERR", url, exc)
