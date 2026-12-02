"""Load the curated list of listed new-age / startup companies.

Membership of this list is a manual taxonomy, not an official classification.
The numbers joined onto it later (prices, fundamentals, policy) are real; the
label "startup" is editorial and the note column says why a name is there.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from ..db import init_db

DEFAULT = Path(__file__).resolve().parent.parent / "seeds" / "listed_startups.csv"


def import_file(path: str | Path = DEFAULT) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"startup seed list not found: {path}")

    rows = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for item in csv.DictReader(handle):
            symbol = (item.get("symbol") or "").strip().upper()
            if not symbol:
                continue
            listed_on = None
            raw_date = (item.get("listed_on") or "").strip()
            if raw_date:
                try:
                    listed_on = dt.date.fromisoformat(raw_date)
                except ValueError:
                    listed_on = None
            rows.append(
                [
                    symbol,
                    (item.get("company") or "").strip(),
                    (item.get("sector") or "").strip(),
                    listed_on,
                    (item.get("note") or "").strip(),
                    "curated",
                ]
            )

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO listed_startups
                (symbol, company, sector, listed_on, note, source)
            VALUES (?,?,?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()
    return {"file": path.name, "rows": len(rows)}
