"""GDELT probe with the documented 5-second spacing."""

from __future__ import annotations

import time

import httpx

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"

requests = [
    ("volume", {"mode": "timelinevol", "query": '"india" "pakistan"'}),
    ("artlist", {"mode": "artlist", "query": '"rbi" "repo rate"', "maxrecords": "3"}),
]

with httpx.Client(timeout=60, follow_redirects=True) as client:
    for index, (label, params) in enumerate(requests):
        if index:
            time.sleep(6)
        try:
            response = client.get(
                BASE,
                params={
                    **params,
                    "format": "json",
                    "startdatetime": "20261001",
                    "enddatetime": "20261130",
                },
            )
            print(f"\n{label}: {response.status_code} len={len(response.text)}")
            print(response.text[:700])
        except Exception as exc:  # noqa: BLE001
            print(f"{label}: ERR {exc}")
