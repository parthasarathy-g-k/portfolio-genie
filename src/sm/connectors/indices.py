"""Official NSE index constituent lists from niftyindices.com.

Free CSV, no key, and it carries industry + ISIN — which also gives us a
sector map for scoring.
"""

from __future__ import annotations

import csv
import datetime as dt
import io

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

FILES = {
    "NIFTY 50": "ind_nifty50list.csv",
    "NIFTY 100": "ind_nifty100list.csv",
    "NIFTY 200": "ind_nifty200list.csv",
    "NIFTY 500": "ind_nifty500list.csv",
    "NIFTY MIDCAP 150": "ind_niftymidcap150list.csv",
    "NIFTY SMALLCAP 250": "ind_niftysmallcap250list.csv",
}
_BASE = "https://niftyindices.com/IndexConstituent/"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0"}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def constituents(index: str = "NIFTY 50") -> list[dict]:
    filename = FILES.get(index.upper())
    if not filename:
        raise ValueError(f"unknown index {index!r}; known: {sorted(FILES)}")
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_BASE + filename)
        response.raise_for_status()
        text = response.text

    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    rows = []
    for row in reader:
        symbol = (row.get("Symbol") or "").strip()
        if not symbol:
            continue
        rows.append(
            {
                "symbol": symbol.upper(),
                "company": (row.get("Company Name") or "").strip(),
                "industry": (row.get("Industry") or "").strip(),
                "isin": (row.get("ISIN Code") or "").strip(),
            }
        )
    if not rows:
        raise RuntimeError(f"no constituents parsed for {index}")
    return rows


def store(index: str, rows: list[dict]) -> int:
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO index_constituents
                (index_name, symbol, company, industry, isin, as_of)
            VALUES (?,?,?,?,?,?)
            """,
            [
                [
                    index.upper(),
                    row["symbol"],
                    row["company"],
                    row["industry"],
                    row["isin"],
                    dt.date.today(),
                ]
                for row in rows
            ],
        )
        # Backfill industry onto fundamentals where it is missing.
        for row in rows:
            if row.get("industry"):
                con.execute(
                    """
                    UPDATE fundamentals
                    SET industry = ?
                    WHERE upper(symbol) = ? AND industry IS NULL
                    """,
                    [row["industry"], row["symbol"].upper()],
                )
    finally:
        con.close()
    return len(rows)
