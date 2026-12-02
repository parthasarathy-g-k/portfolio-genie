"""Inspect annual filings for a sample symbol and one older XBRL's contexts."""

from __future__ import annotations

from collections import Counter

from lxml import etree

from sm.connectors.nse_fundamentals import fetch_xbrl, list_filings

filings = list_filings("EXAMPLE")
print("filings:", len(filings))
for row in filings:
    print(
        row.get("toDate"),
        "|",
        row.get("consolidated"),
        "|",
        row.get("indAs"),
        "|",
        row.get("broadCastDate"),
        "|",
        (row.get("xbrl") or "")[-40:],
    )

older = [r for r in filings if r.get("toDate", "").endswith("2022")]
if older:
    url = older[0]["xbrl"]
    print("\n--- inspecting", url)
    content = fetch_xbrl(url)
    root = etree.fromstring(content)
    facts_by_ctx = {}
    for el in root.iter():
        cid = el.get("contextRef")
        if cid:
            facts_by_ctx.setdefault(cid, {})[etree.QName(el).localname] = (el.text or "").strip()

    contexts = root.findall(".//{http://www.xbrl.org/2003/instance}context")
    print("contexts:", len(contexts))
    for ctx in contexts:
        dims = sum(
            1 for m in ctx.iter() if etree.QName(m).localname in {"explicitMember", "typedMember"}
        )
        cid0 = ctx.get("id")
        facts0 = facts_by_ctx.get(cid0, {})
        if not (
            facts0.get("RevenueFromOperations")
            or facts0.get("Assets")
            or facts0.get("NatureOfReportStandaloneConsolidated")
        ):
            continue
        start = ctx.find(".//{http://www.xbrl.org/2003/instance}startDate")
        end = ctx.find(".//{http://www.xbrl.org/2003/instance}endDate")
        instant = ctx.find(".//{http://www.xbrl.org/2003/instance}instant")
        cid = ctx.get("id")
        facts = facts_by_ctx.get(cid, {})
        print(
            cid,
            "start=",
            start.text if start is not None else None,
            "end=",
            end.text if end is not None else None,
            "instant=",
            instant.text if instant is not None else None,
            "| nature=",
            facts.get("NatureOfReportStandaloneConsolidated"),
            "| revenue=",
            facts.get("RevenueFromOperations"),
            "| income=",
            facts.get("Income"),
            "| pbt=",
            facts.get("ProfitBeforeTax"),
            "| assets=",
            facts.get("Assets"),
        )

    names = Counter(etree.QName(el).localname for el in root.iter() if el.get("contextRef"))
    print("\ntop facts:", names.most_common(20))
