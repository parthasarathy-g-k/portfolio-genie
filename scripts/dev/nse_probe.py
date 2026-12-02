"""Probe official Indian fundamentals endpoints. Dev utility."""

from __future__ import annotations

import httpx

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

NSE_URLS = [
    "https://www.nseindia.com/api/results-comparision?symbol=EXAMPLE",
    "https://www.nseindia.com/api/corporates-financial-results?index=equities&period=Annual",
    "https://www.nseindia.com/api/integrated-filing-results?symbol=EXAMPLE",
]

BSE_URLS = [
    "https://api.bseindia.com/BseIndiaAPI/api/CorpFinancialResult/w?scripcode=500209&type=A",
    "https://api.bseindia.com/BseIndiaAPI/api/CorpAnnualReport/w?scripcode=500209",
]

with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30) as client:
    home = client.get("https://www.nseindia.com/")
    print("NSE home:", home.status_code, len(home.content), "cookies:", len(client.cookies))

    for url in NSE_URLS:
        try:
            response = client.get(url)
            print("\nNSE", response.status_code, len(response.text), url)
            print(response.text[:600].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nNSE ERR", url, exc)

bse_headers = {
    **HEADERS,
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
}
with httpx.Client(headers=bse_headers, follow_redirects=True, timeout=30) as client:
    for url in BSE_URLS:
        try:
            response = client.get(url)
            print("\nBSE", response.status_code, len(response.text), url)
            print(response.text[:600].replace("\n", " "))
        except Exception as exc:  # noqa: BLE001
            print("\nBSE ERR", url, exc)
