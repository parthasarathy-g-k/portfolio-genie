"""Import a dated event list from CSV.

Columns: event_date,category,event_type,title,symbol,market,detail,source_url
`symbol` may be blank for market-wide events.

This is the fallback for events that have no free machine-readable feed —
geopolitics, elections, budget dates — which a research pass can supply.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from ..research import events


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def import_file(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"event CSV not found: {path}")

    added = skipped = 0
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            day = _date(row.get("event_date") or row.get("date"))
            title = (row.get("title") or "").strip()
            if day is None or not title:
                skipped += 1
                continue
            events.add_event(
                day,
                (row.get("category") or "geopolitics").strip() or "geopolitics",
                (row.get("event_type") or "event").strip() or "event",
                title,
                symbol=(row.get("symbol") or "").strip().upper() or None,
                market=(row.get("market") or "IN").strip().upper() or "IN",
                detail=(row.get("detail") or "").strip() or None,
                source="csv",
                source_url=(row.get("source_url") or "").strip() or None,
                event_key=f"{day}|{title}|{row.get('symbol') or ''}",
            )
            added += 1
    return {"file": path.name, "added": added, "skipped": skipped}
