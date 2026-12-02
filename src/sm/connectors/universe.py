"""Fetch a US large-cap ticker universe.

Wikipedia's S&P 500 list is free and current. It is only a ticker source; all
numbers come from prices and EDGAR afterwards. If the page cannot be parsed we
fail loudly rather than substituting a stale hardcoded list.
"""

from __future__ import annotations

import pandas as pd

_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0"}


def sp500() -> list[dict]:
    tables = pd.read_html(_URL, storage_options=_HEADERS)
    if not tables:
        raise ValueError("no tables found on the S&P 500 page")
    frame = tables[0]
    frame.columns = [str(column).strip() for column in frame.columns]

    symbol_column = next(
        (c for c in frame.columns if c.lower() in {"symbol", "ticker symbol"}),
        None,
    )
    name_column = next(
        (c for c in frame.columns if c.lower() in {"security", "company"}),
        None,
    )
    sector_column = next(
        (c for c in frame.columns if c.lower() in {"gics sector", "sector"}),
        None,
    )
    if symbol_column is None:
        raise ValueError(f"unexpected columns: {list(frame.columns)}")

    rows = []
    for _, row in frame.iterrows():
        symbol = str(row[symbol_column]).strip().upper().replace(".", "-")
        if not symbol or symbol == "NAN":
            continue
        rows.append(
            {
                "symbol": symbol,
                "company": str(row[name_column]).strip() if name_column else symbol,
                "industry": str(row[sector_column]).strip() if sector_column else None,
            }
        )
    if len(rows) < 400:
        raise ValueError(f"only parsed {len(rows)} tickers; page layout likely changed")
    return rows
