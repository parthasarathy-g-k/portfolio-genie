"""Show direction fields for equity-only insider rows."""

from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=60) as client:
    rows = client.get("https://www.nseindia.com/api/corporates-pit?symbol=EXAMPLE").json()["data"]

for row in rows:
    if "equity" not in (row.get("secType") or "").lower():
        continue
    print(
        row.get("acqfromDt"),
        "|",
        row.get("acqName"),
        "| mode=",
        row.get("acqMode"),
        "| txn=",
        row.get("tdpTransactionType"),
        "| buyQty=",
        row.get("buyQuantity"),
        "| sellQty=",
        row.get("sellquantity"),
        "| buyVal=",
        row.get("buyValue"),
        "| sellVal=",
        row.get("sellValue"),
        "| secAcq=",
        row.get("secAcq"),
        "| secVal=",
        row.get("secVal"),
    )
