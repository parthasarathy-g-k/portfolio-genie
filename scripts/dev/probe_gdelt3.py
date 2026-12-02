"""Single GDELT request with a browser UA after a longer pause."""

from __future__ import annotations

import time

import httpx

time.sleep(20)

with httpx.Client(
    timeout=60,
    follow_redirects=True,
    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0"},
) as client:
    response = client.get(
        "https://api.gdeltproject.org/api/v2/doc/doc",
        params={
            "query": '"india" "pakistan"',
            "mode": "timelinevol",
            "format": "json",
            "startdatetime": "20261001",
            "enddatetime": "20261130",
        },
    )
    print(response.status_code, len(response.text))
    print(response.text[:500])
