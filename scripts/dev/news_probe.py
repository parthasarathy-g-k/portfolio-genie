"""Probe free news RSS feeds for Indian equities."""

from __future__ import annotations

import httpx

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0"}

URLS = [
    "https://news.google.com/rss/search?q=EXAMPLE+stock&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=%22EXAMPLE%22+when:7d&hl=en-IN&gl=IN&ceid=IN:en",
    "https://economictimes.indiatimes.com/markets/rss.cfm?mt=0&ml=0",
    "https://www.business-standard.com/rss/markets-106.rss",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=45) as client:
    for url in URLS:
        try:
            response = client.get(url)
            print("\n", response.status_code, len(response.content), url)
            print(response.text[:400].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nERR", url, exc)
