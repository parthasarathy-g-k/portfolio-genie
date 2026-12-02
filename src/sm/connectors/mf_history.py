"""Historical NAV per scheme from mfapi.in.

AMFI's daily file gives one row per scheme; mfapi.in keeps the full series, which
is what fund volatility and ERC need.
"""

from __future__ import annotations

import datetime as dt
import time

import httpx
import polars as pl
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_URL = "https://api.mfapi.in/mf/{code}"
_HEADERS = {"User-Agent": "sm-personal-research/0.1"}

_NAV_SCHEMA = {
    "scheme_code": pl.String,
    "nav_date": pl.Date,
    "nav": pl.Float64,
    "scheme_name": pl.String,
    "category": pl.String,
    "source": pl.String,
}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(code: str) -> dict:
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_URL.format(code=code))
        response.raise_for_status()
        return response.json()


def ingest(codes: list[str], delay: float = 0.2) -> dict:
    rows = []
    loaded = 0
    errors: list[str] = []

    for code in codes:
        try:
            payload = fetch(code)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{code}: {exc}")
            continue

        meta = payload.get("meta") or {}
        name = meta.get("scheme_name") or ""
        category = meta.get("scheme_category") or ""
        for point in payload.get("data") or []:
            raw_date = point.get("date")
            raw_nav = point.get("nav")
            if not raw_date or not raw_nav:
                continue
            try:
                nav_date = dt.datetime.strptime(raw_date, "%d-%m-%Y").date()
                nav = float(raw_nav)
            except ValueError:
                continue
            rows.append([str(code), nav_date, nav, name, category, "mfapi"])

        loaded += 1
        time.sleep(delay)

    if not rows:
        raise ValueError(f"no NAV history fetched ({errors[:3]})")

    con = init_db()
    try:
        frame = pl.DataFrame(rows, schema=_NAV_SCHEMA, orient="row")
        con.register("incoming_nav", frame)
        con.execute(
            """
            INSERT OR REPLACE INTO mf_nav
                (scheme_code, nav_date, nav, scheme_name, category, source)
            SELECT scheme_code, nav_date, nav, scheme_name, category, source
            FROM incoming_nav
            """
        )
    finally:
        con.close()

    return {"schemes": loaded, "rows": len(rows), "errors": errors}
