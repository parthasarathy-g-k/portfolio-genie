"""Inspect an Indian Ind-AS XBRL instance document. Dev utility."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import httpx
from lxml import etree

URL = (
    sys.argv[1]
    if len(sys.argv) > 1
    else ("https://nsearchives.nseindia.in/corporate/xbrl/INDAS_121084_1400896_25032025122849.xml")
)

out = Path("data/raw/probe/sample.xbrl")
out.parent.mkdir(parents=True, exist_ok=True)

with httpx.Client(
    headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
        "Referer": "https://www.nseindia.com/",
    },
    follow_redirects=True,
    timeout=90,
) as client:
    response = client.get(URL)
    response.raise_for_status()
    out.write_bytes(response.content)
    print("bytes:", len(response.content), "content-type:", response.headers.get("content-type"))

root = etree.parse(str(out)).getroot()
print("root:", etree.QName(root).localname)
print("namespaces:")
for prefix, uri in (root.nsmap or {}).items():
    print(" ", prefix, "=", uri)

facts = [el for el in root.iter() if el.get("contextRef")]
print("\nfacts with contextRef:", len(facts))

names = Counter(etree.QName(el).localname for el in facts)
print("\nTop 40 fact names:")
for name, count in names.most_common(40):
    print(f"  {count:>4}  {name}")

contexts = root.findall(".//{*}context")
print("\ncontexts:", len(contexts))
for ctx in contexts[:3]:
    print(etree.tostring(ctx, pretty_print=True, encoding="unicode")[:900])

dimensions = Counter()
for ctx in contexts:
    for member in ctx.iter():
        if etree.QName(member).localname in {"explicitMember", "typedMember"}:
            dimensions[(member.get("dimension"), (member.text or "").strip())] += 1
print("\ndimensions:")
for key, count in dimensions.most_common(20):
    print(" ", count, key)

print("\nSample facts:")
for el in facts[:20]:
    print(
        " ",
        etree.QName(el).localname,
        "| ctx=",
        el.get("contextRef"),
        "| unit=",
        el.get("unitRef"),
        "| decimals=",
        el.get("decimals"),
        "| value=",
        (el.text or "").strip()[:40],
    )
