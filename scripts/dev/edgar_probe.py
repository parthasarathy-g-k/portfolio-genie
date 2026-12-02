"""Inspect raw EDGAR debt concepts for one period. Dev utility.

Usage: uv run python scripts/dev/edgar_probe.py 320193 2021-09-25
"""

from __future__ import annotations

import sys

from sm.connectors.edgar import fetch

CONCEPTS = (
    "LongTermDebt",
    "LongTermDebtCurrent",
    "LongTermDebtNoncurrent",
    "CommercialPaper",
    "OtherShortTermBorrowings",
    "StockholdersEquity",
    "Liabilities",
)

cik = sys.argv[1] if len(sys.argv) > 1 else "320193"
period = sys.argv[2] if len(sys.argv) > 2 else "2021-09-25"

facts = fetch(cik)["facts"]["us-gaap"]
for concept in CONCEPTS:
    node = facts.get(concept)
    if not node:
        print(f"{concept:<28} MISSING")
        continue
    entries = [
        (e.get("val"), e.get("fp"), e.get("form"), e.get("filed"))
        for e in (node.get("units") or {}).get("USD", [])
        if e.get("end") == period
    ]
    print(f"{concept:<28} {entries}")
