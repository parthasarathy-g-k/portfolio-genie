"""Debug context/fact matching in one older filing."""

from __future__ import annotations

from collections import Counter

from lxml import etree

from sm.connectors.nse_fundamentals import fetch_xbrl, list_filings

filings = list_filings("EXAMPLE")
row = next(
    r
    for r in filings
    if r.get("toDate") == "31-Mar-2022" and r.get("consolidated") == "Consolidated"
)
content = fetch_xbrl(row["xbrl"])
root = etree.fromstring(content)

refs = Counter(el.get("contextRef") for el in root.iter() if el.get("contextRef"))
print("distinct contextRefs:", len(refs))
print("top refs:", refs.most_common(10))

contexts = root.findall(".//{http://www.xbrl.org/2003/instance}context")
ids = [c.get("id") for c in contexts]
print("context ids sample:", ids[:10])
print("refs in ids:", sum(1 for r in refs if r in set(ids)), "of", len(refs))
print("OneD in ids:", "OneD" in set(ids), "FourD in ids:", "FourD" in set(ids))
print("missing refs:", [r for r in refs if r not in set(ids)][:10])
print("root children:", [(etree.QName(c).localname, c.get("id")) for c in root][:8])

for cid in list(refs)[:3]:
    facts = {}
    for el in root.iter():
        if el.get("contextRef") == cid:
            facts[etree.QName(el).localname] = (el.text or "").strip()
    print("\n", cid, "facts:", len(facts))
    for key in (
        "NatureOfReportStandaloneConsolidated",
        "RevenueFromOperations",
        "Assets",
        "Income",
    ):
        print("   ", key, "=", facts.get(key))

balance_facts = {}
for el in root.iter():
    if el.get("contextRef") == "OneI":
        balance_facts[etree.QName(el).localname] = (el.text or "").strip()
print("\nOneI facts:", balance_facts)

from sm.connectors import nse_fundamentals as nf

row = nf.parse_instance(content, known_at=None)
print("\nparse_instance result:", "None" if row is None else "row")

if row is None:
    from collections import defaultdict

    facts_by_ctx = defaultdict(dict)
    for el in root.iter():
        cid = el.get("contextRef")
        if cid:
            facts_by_ctx[cid][etree.QName(el).localname] = (el.text or "").strip()
    durations = []
    for ctx in contexts:
        cid = ctx.get("id")
        start = ctx.find(".//{http://www.xbrl.org/2003/instance}startDate")
        end = ctx.find(".//{http://www.xbrl.org/2003/instance}endDate")
        if start is None or end is None:
            continue
        value = nf._as_float(facts_by_ctx[cid].get("RevenueFromOperations"))
        if value is not None:
            durations.append(
                (cid, value, facts_by_ctx[cid].get("NatureOfReportStandaloneConsolidated"))
            )
    print("duration candidates:", durations)
