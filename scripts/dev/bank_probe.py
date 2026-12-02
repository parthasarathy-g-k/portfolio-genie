"""Inspect bank/NBFC filings and their XBRL element names."""

from __future__ import annotations

from collections import Counter

from lxml import etree

from sm.connectors.nse_fundamentals import fetch_xbrl, list_filings

for symbol in ("EXAMPLE", "SAMPLE1", "SAMPLE2", "SAMPLE3"):
    print("\n=====", symbol)
    try:
        rows = list_filings(symbol)
    except Exception as exc:  # noqa: BLE001
        print("ERR", exc)
        continue
    print("filings:", len(rows))
    for row in rows[:5]:
        print(
            row.get("toDate"),
            "| bank=",
            row.get("bank"),
            "|",
            row.get("consolidated"),
            "|",
            row.get("indAs"),
            "|",
            (row.get("xbrl") or "")[-30:],
        )

    annual = [
        r
        for r in rows
        if r.get("toDate")
        and r.get("toDate").endswith("2024")
        and r.get("consolidated") == "Consolidated"
        and r.get("xbrl")
    ]
    if not annual:
        print("no 2024 consolidated XBRL")
        continue
    content = fetch_xbrl(annual[0]["xbrl"])
    root = etree.fromstring(content)
    names = Counter(etree.QName(el).localname for el in root.iter() if el.get("contextRef"))
    interesting = [
        (name, count)
        for name, count in names.most_common(200)
        if any(
            token in name
            for token in (
                "Interest",
                "Income",
                "Revenue",
                "Profit",
                "Assets",
                "Liabilit",
                "Equity",
                "Borrow",
                "Deposit",
                "Provision",
                "NPA",
                "Capital",
            )
        )
    ]
    for name, count in interesting[:45]:
        print(f"  {count:>3} {name}")
