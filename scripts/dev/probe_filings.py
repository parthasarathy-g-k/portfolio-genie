"""Compare the NSE results endpoint for a failing and a working symbol."""

from __future__ import annotations

import httpx

from sm.connectors.nse_fundamentals import _HEADERS, list_filings

for symbol in ("AARTIIND", "360ONE", "AAVAS", "ABBOTINDIA"):
    try:
        rows = list_filings(symbol)
        print(f"{symbol}: {len(rows)} filings", flush=True)
        for row in rows[:3]:
            print(
                "   ",
                {
                    "period": row.get("period"),
                    "indAs": row.get("indAs"),
                    "consolidated": row.get("consolidated"),
                    "xbrl": bool(row.get("xbrl")),
                    "fy": row.get("toDate") or row.get("filingDate"),
                },
                flush=True,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"{symbol}: ERR {exc}", flush=True)

# Raw response for the failing one, to see the shape.
url = "https://www.nseindia.com/api/corporates-financial-results"
with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
    response = client.get(url, params={"index": "equities", "period": "Annual", "symbol": "360ONE"})
    print("status", response.status_code, "len", len(response.text), flush=True)
    print(response.text[:400], flush=True)
