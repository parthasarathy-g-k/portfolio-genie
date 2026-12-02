"""Dump one insider-trading payload."""

from __future__ import annotations

import json

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    payload = client.get("https://www.nseindia.com/api/corporates-pit?symbol=EXAMPLE").json()

print("keys:", sorted(payload))
rows = payload.get("data") or []
print("rows:", len(rows))
if rows:
    print("\nrecord keys:", sorted(rows[0]))
    print(json.dumps(rows[0], indent=2)[:1500])
    print("\nlast record:")
    print(json.dumps(rows[-1], indent=2)[:800])
