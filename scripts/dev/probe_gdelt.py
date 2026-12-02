"""Check the GDELT DOC 2.0 API for a usable volume series."""

from __future__ import annotations

import httpx

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"

queries = [
    ("volume", {"query": '"india" "pakistan"', "mode": "timelinevol", "format": "json"}),
    (
        "artlist",
        {"query": '"rbi" "repo rate"', "mode": "artlist", "format": "json", "maxrecords": "5"},
    ),
]

with httpx.Client(timeout=60, follow_redirects=True) as client:
    for label, params in queries:
        params = {
            **params,
            "startdatetime": "20261001",
            "enddatetime": "20261130",
        }
        try:
            response = client.get(BASE, params=params)
            print(f"\n{label}: {response.status_code} len={len(response.text)}")
            print(response.text[:600])
        except Exception as exc:  # noqa: BLE001
            print(f"{label}: ERR {exc}")
