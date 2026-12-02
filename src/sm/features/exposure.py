"""Symbol ↔ theme map derived from imported macro context.

This is **evidence strength**, not revenue exposure. A company appears because a
research row named its ticker; the score says how much dated, sourced evidence
exists and which way it leans. It is context only and never enters allocation.

Deterministic by design:
  weight   = 0.5 ** (age_days / half_life_days)
  evidence = weight_mass / (weight_mass + 2)      → 0..1
  tilt     = signed_weight / weight_mass          → -1..1
"""

from __future__ import annotations

import datetime as dt

from ..db import query

STANCE_WEIGHT = {
    "supportive": 1.0,
    "india_tailwind": 1.0,
    "bullish": 1.0,
    "easing": 1.0,
    "inflow": 1.0,
    "net_long": 1.0,
    "announced": 1.0,
    "disbursed": 1.0,
    "restrictive": -1.0,
    "india_headwind": -1.0,
    "bearish": -1.0,
    "tightening": -1.0,
    "outflow": -1.0,
    "net_short": -1.0,
    "hawkish": -1.0,
    "hawkish_hold": -0.5,
}

HALF_LIFE_DAYS = 365


def _date(value) -> dt.date | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def stance_weight(stance: str | None) -> float:
    return STANCE_WEIGHT.get((stance or "").strip().lower(), 0.0)


def direction(tilt: float, positives: int, negatives: int) -> str:
    if tilt >= 0.2:
        return "tailwind"
    if tilt <= -0.2:
        return "headwind"
    if positives and negatives:
        return "mixed"
    return "neutral"


def aggregate(
    rows: list[dict],
    as_of: dt.date | None = None,
    half_life: int = HALF_LIFE_DAYS,
) -> list[dict]:
    """Group linked macro rows into one record per (symbol, theme) pair."""
    as_of = as_of or dt.date.today()
    groups: dict[tuple[str, str], dict] = {}

    for row in rows:
        raw_symbols = str(row.get("symbol") or "")
        symbols = {
            part.strip().upper()
            for part in raw_symbols.replace(",", ";").split(";")
            if part.strip()
        }
        theme = str(row.get("theme") or "").strip()
        dimension = str(row.get("dimension") or "").strip().lower()
        event_date = _date(row.get("event_date"))
        if not symbols or not theme or event_date is None:
            continue

        age = max(0, (as_of - event_date).days)
        weight = 0.5 ** (age / half_life) if half_life else 1.0
        signed = stance_weight(row.get("stance")) * weight

        for symbol in symbols:
            key = (symbol, theme)
            group = groups.setdefault(
                key,
                {
                    "symbol": symbol,
                    "theme": theme,
                    "events": 0,
                    "mass": 0.0,
                    "signed": 0.0,
                    "positives": 0,
                    "negatives": 0,
                    "dimensions": set(),
                    "latest": event_date,
                    "note": "",
                    "source": "",
                },
            )
            group["events"] += 1
            group["mass"] += weight
            group["signed"] += signed
            if dimension:
                group["dimensions"].add(dimension)
            stance = (row.get("stance") or "").strip().lower()
            if STANCE_WEIGHT.get(stance, 0.0) > 0:
                group["positives"] += 1
            elif STANCE_WEIGHT.get(stance, 0.0) < 0:
                group["negatives"] += 1
            if event_date >= group["latest"]:
                group["latest"] = event_date
                group["note"] = str(row.get("note") or "")
                group["source"] = str(row.get("source_url") or "")

    out = []
    for group in groups.values():
        mass = group["mass"]
        tilt = group["signed"] / mass if mass else 0.0
        evidence = mass / (mass + 2.0) if mass else 0.0
        out.append(
            {
                "symbol": group["symbol"],
                "theme": group["theme"],
                "events": group["events"],
                "evidence": round(evidence, 3),
                "tilt": round(tilt, 3),
                "direction": direction(tilt, group["positives"], group["negatives"]),
                "dimensions": ",".join(sorted(group["dimensions"])),
                "latest": group["latest"],
                "note": group["note"],
                "source": group["source"],
            }
        )
    out.sort(key=lambda row: (row["evidence"], row["events"]), reverse=True)
    return out


def build(days: int = 1095, half_life: int = HALF_LIFE_DAYS) -> list[dict]:
    """Compute the map from `macro_events` rows that name a ticker and theme."""
    cutoff = dt.date.today() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT symbol, theme, dimension, event_date, stance, note, source_url
        FROM macro_events
        WHERE event_date >= ?
          AND coalesce(symbol, '') <> ''
          AND coalesce(theme, '') <> ''
        ORDER BY event_date
        """,
        [cutoff],
    )
    if frame.is_empty():
        return []
    return aggregate(frame.to_dicts(), half_life=half_life)
