"""Dump NSE fundamentals payload shapes. Dev utility."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

out = Path("data/raw/probe")
out.mkdir(parents=True, exist_ok=True)

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=45) as client:
    cmp = client.get("https://www.nseindia.com/api/results-comparision?symbol=EXAMPLE").json()
    (out / "results_comparision.json").write_text(json.dumps(cmp, indent=2), encoding="utf-8")
    rows = cmp.get("resCmpData") or []
    print("comparision rows:", len(rows))
    if rows:
        print("\n--- keys and first value ---")
        for key in sorted(rows[0]):
            print(f"{key} = {rows[0][key]}")
        print("\n--- dates ---")
        for row in rows[:8]:
            print(row.get("re_create_dt"), row.get("re_period"), row.get("re_consolidated"))

    annual = client.get(
        "https://www.nseindia.com/api/corporates-financial-results?index=equities&period=Annual"
    ).json()
    (out / "financial_results_annual.json").write_text(
        json.dumps(annual, indent=2), encoding="utf-8"
    )
    print("\nannual filings:", len(annual))
    if annual:
        print("\n--- filing keys ---")
        for key in sorted(annual[0]):
            print(f"{key} = {annual[0][key]}")
    sample_rows = [row for row in annual if row.get("symbol") == "EXAMPLE"]
    print("\nEXAMPLE annual rows:", len(sample_rows))
    for row in sample_rows[:3]:
        print(json.dumps(row, indent=2)[:1200])
