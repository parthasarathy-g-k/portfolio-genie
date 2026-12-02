"""Probe congress trades and USAspending APIs."""

from __future__ import annotations

import json

import httpx

with httpx.Client(timeout=45, follow_redirects=True) as client:
    try:
        response = client.get("https://bargo.ai/free-apis/congress/v1/trades/USSAMPLE?limit=2")
        print("CONGRESS", response.status_code, len(response.text))
        print(response.text[:700])
    except Exception as exc:  # noqa: BLE001
        print("CONGRESS ERR", exc)

    body = {
        "filters": {
            "recipient_search_text": ["Example Corp"],
            "award_type_codes": ["A", "B", "C", "D"],
            "time_period": [{"start_date": "2024-01-01", "end_date": "2026-11-29"}],
        },
        "fields": [
            "Award ID",
            "Recipient Name",
            "Award Amount",
            "Awarding Agency",
            "Start Date",
            "Description",
        ],
        "page": 1,
        "limit": 5,
        "sort": "Award Amount",
        "order": "desc",
        "subawards": False,
    }
    try:
        response = client.post(
            "https://api.usaspending.gov/api/v2/search/spending_by_award/",
            json=body,
        )
        print("\nUSASPENDING", response.status_code, len(response.text))
        payload = response.json()
        print("keys:", list(payload))
        for row in (payload.get("results") or [])[:3]:
            print(json.dumps(row, indent=2)[:500])
    except Exception as exc:  # noqa: BLE001
        print("USASPENDING ERR", exc)
