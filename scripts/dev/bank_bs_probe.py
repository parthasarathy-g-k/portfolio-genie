"""Dump a bank's balance-sheet fact names and the context that carries them."""

from __future__ import annotations

from collections import defaultdict

from lxml import etree

from sm.connectors.nse_fundamentals import fetch_xbrl, list_filings

rows = list_filings("EXAMPLE")
filing = next(
    r
    for r in rows
    if r.get("toDate") == "31-Mar-2024"
    and r.get("consolidated") == "Consolidated"
    and r.get("xbrl")
)
content = fetch_xbrl(filing["xbrl"])
root = etree.fromstring(content)

facts: dict[str, dict[str, str]] = defaultdict(dict)
for el in root.iter():
    cid = el.get("contextRef")
    if cid:
        facts[cid][etree.QName(el).localname] = (el.text or "").strip()

for cid, data in facts.items():
    if "Assets" not in data:
        continue
    print("context:", cid)
    for key in sorted(data):
        if any(
            token in key
            for token in (
                "Assets",
                "Liabilit",
                "Equity",
                "Capital",
                "Reserve",
                "Deposit",
                "Borrow",
                "Advance",
                "Cash",
                "Balance",
                "Investment",
            )
        ):
            print(f"  {key} = {data[key]}")
