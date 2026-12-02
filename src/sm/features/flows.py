"""Positioning score from FII/DII cash activity.

NSE only publishes the latest session, so this accumulates. Until there are at
least five sessions, the score stays neutral rather than pretending one day is
a trend.
"""

from __future__ import annotations

import math

from ..db import query


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def _label(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= 65:
        return "supportive"
    if score >= 45:
        return "neutral"
    if score >= 30:
        return "cautious"
    return "heavy selling"


def snapshot() -> dict:
    frame = query("SELECT trade_date, category, net_value FROM flows_daily ORDER BY trade_date")
    if frame.is_empty():
        return {
            "score": None,
            "label": "unknown",
            "days": 0,
            "latest_date": None,
            "fii_latest": None,
            "dii_latest": None,
            "fii_5d": None,
            "dii_5d": None,
            "fii_20d": None,
            "dii_20d": None,
            "insufficient": True,
        }

    rows = frame.to_dicts()
    dates = sorted({row["trade_date"] for row in rows})
    latest_date = dates[-1]
    days = len(dates)

    def series(category: str) -> list[float]:
        return [
            float(row["net_value"])
            for row in rows
            if row["category"] == category and row["net_value"] is not None
        ]

    fii = series("FII/FPI")
    dii = series("DII")
    latest_fii = fii[-1] if fii else None
    latest_dii = dii[-1] if dii else None

    if days < 5:
        return {
            "score": 50.0,
            "label": "neutral (accumulating)",
            "days": days,
            "latest_date": latest_date,
            "fii_latest": latest_fii,
            "dii_latest": latest_dii,
            "fii_5d": sum(fii[-5:]),
            "dii_5d": sum(dii[-5:]),
            "fii_20d": sum(fii[-20:]),
            "dii_20d": sum(dii[-20:]),
            "insufficient": True,
        }

    window = min(20, days)
    fii_20 = sum(fii[-window:])
    dii_20 = sum(dii[-window:])
    scale = math.sqrt(window) * (
        sum(abs(v) for v in fii[-window:]) / max(len(fii[-window:]), 1) or 1.0
    )
    score = _clip(50.0 + (fii_20 + dii_20) / scale * 15.0)

    return {
        "score": round(score, 1),
        "label": _label(score),
        "days": days,
        "latest_date": latest_date,
        "fii_latest": latest_fii,
        "dii_latest": latest_dii,
        "fii_5d": sum(fii[-5:]),
        "dii_5d": sum(dii[-5:]),
        "fii_20d": fii_20,
        "dii_20d": dii_20,
        "insufficient": False,
    }
