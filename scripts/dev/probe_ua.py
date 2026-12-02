"""Which User-Agent does SEC accept for company_tickers.json?"""

from __future__ import annotations

import httpx

URL = "https://www.sec.gov/files/company_tickers.json"
AGENTS = [
    "sm-personal-research (personal use; set SM_SEC_UA with your email)",
    "sm-personal-research/0.1 (personal research)",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36",
    "personal-research (set SM_SEC_UA with a real contact)",
]

for agent in AGENTS:
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as client:
            response = client.get(
                URL,
                headers={
                    "User-Agent": agent,
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip, deflate",
                    "Host": "www.sec.gov",
                },
            )
        print(f"{response.status_code}  {agent[:60]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"ERR {exc}  {agent[:40]}", flush=True)
