"""Create a sample research CSV for the new dimensions."""

from __future__ import annotations

import csv
from pathlib import Path

HEADER = [
    "kind",
    "country",
    "symbol",
    "isin",
    "scheme",
    "event_type",
    "amount",
    "event_date",
    "note",
    "source_url",
    "theme",
    "exposure",
    "rationale",
    "source",
    "company",
    "sector",
    "round",
    "deal_date",
    "investors",
]

rows = [
    {
        "kind": "theme",
        "country": "IN",
        "symbol": "EXAMPLE",
        "theme": "AI services",
        "exposure": "0.7",
        "rationale": "Large IT services exposure to enterprise AI",
        "source": "analyst mapping",
    },
    {
        "kind": "theme",
        "country": "IN",
        "symbol": "EXAMPLE",
        "theme": "Cloud",
        "exposure": "0.6",
        "rationale": "Cloud migration revenue",
        "source": "analyst mapping",
    },
    {
        "kind": "theme",
        "country": "IN",
        "symbol": "SAMPLE1",
        "theme": "Consumer staples",
        "exposure": "0.9",
        "rationale": "Cigarettes, FMCG, hotels",
        "source": "analyst mapping",
    },
    {
        "kind": "startup",
        "country": "IN",
        "company": "Example AI Labs",
        "sector": "AI",
        "round": "Series B",
        "amount": "250000000",
        "deal_date": "2026-06-01",
        "investors": "Peak XV, Accel",
        "source_url": "https://example.com/deal",
    },
]

path = Path("samples/research_sample.csv")
path.parent.mkdir(parents=True, exist_ok=True)
with path.open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=HEADER)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in HEADER})

print("wrote", path)
