"""Map XBRL contexts and key facts. Dev utility."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from lxml import etree

path = Path("data/raw/probe/sample.xbrl")
root = etree.parse(str(path)).getroot()
ns = {"xbrli": "http://www.xbrl.org/2003/instance"}

facts_by_ctx: dict[str, dict[str, str]] = {}
for el in root.iter():
    ctx = el.get("contextRef")
    if not ctx:
        continue
    facts_by_ctx.setdefault(ctx, {})[etree.QName(el).localname] = (el.text or "").strip()

contexts = {}
for ctx in root.findall(".//xbrli:context", ns):
    cid = ctx.get("id")
    start = ctx.find(".//xbrli:startDate", ns)
    end = ctx.find(".//xbrli:endDate", ns)
    instant = ctx.find(".//xbrli:instant", ns)
    dims = [
        etree.QName(m).localname
        for m in ctx.iter()
        if etree.QName(m).localname in {"explicitMember", "typedMember"}
    ]
    contexts[cid] = {
        "start": start.text if start is not None else None,
        "end": end.text if end is not None else None,
        "instant": instant.text if instant is not None else None,
        "dims": len(dims),
    }

print("contexts and key facts:")
for cid, info in contexts.items():
    facts = facts_by_ctx.get(cid, {})
    nature = facts.get("NatureOfReportStandaloneConsolidated")
    print(f"\n{cid}: {info} nature={nature}")
    for key in (
        "RevenueFromOperations",
        "Income",
        "Expenses",
        "ProfitBeforeTax",
        "ProfitLossForPeriod",
        "ProfitLossForPeriodFromContinuingOperations",
        "DilutedEarningsLossPerShareFromContinuingOperations",
        "BasicEarningsLossPerShareFromContinuingOperations",
        "Assets",
        "Liabilities",
        "Equity",
        "CashAndCashEquivalents",
        "Borrowings",
        "NetCashFlowsFromUsedInOperatingActivities",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "LevelOfRoundingUsedInFinancialStatements",
    ):
        if key in facts:
            print(f"    {key} = {facts[key]}")

print("\nall fact names:")
for name, count in sorted(
    Counter(etree.QName(el).localname for el in root.iter() if el.get("contextRef")).items()
):
    print(f"  {count:>3} {name}")
