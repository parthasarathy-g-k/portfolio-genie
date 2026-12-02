"""Deterministic headline sentiment and event flags.

No model, no API: a finance lexicon plus hard event phrases. Headlines are noisy,
so this is deliberately low-weight and used mainly to surface events for review.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter

from ..db import init_db, query

POSITIVE = {
    "beat",
    "beats",
    "surge",
    "surges",
    "jump",
    "jumps",
    "record",
    "upgrade",
    "upgraded",
    "buyback",
    "dividend",
    "wins",
    "win",
    "contract",
    "expansion",
    "profit",
    "growth",
    "strong",
    "outperform",
    "outperforms",
    "advances",
    "climbs",
    "rises",
    "approval",
    "partnership",
    "raises",
    "rise",
    "gain",
    "gains",
    "rally",
}

NEGATIVE = {
    "miss",
    "misses",
    "fall",
    "falls",
    "slump",
    "downgrade",
    "downgraded",
    "underperform",
    "underperforms",
    "declines",
    "drops",
    "tumbles",
    "slides",
    "probe",
    "fraud",
    "resign",
    "resigns",
    "resignation",
    "pledge",
    "default",
    "penalty",
    "lawsuit",
    "recall",
    "layoff",
    "weak",
    "loss",
    "decline",
    "raid",
    "insolvency",
    "warning",
    "crash",
}

EVENTS = {
    "upgrade": ("upgrade", "upgraded", "raises target"),
    "downgrade": ("downgrade", "downgraded", "cuts target"),
    "guidance_raise": ("raises guidance", "guidance raise", "upgrades guidance"),
    "guidance_cut": ("cuts guidance", "guidance cut", "lowers guidance"),
    "probe": ("probe", "investigation", "raid", "search operation"),
    "fraud": ("fraud", "scam", "misappropriation"),
    "resignation": ("resign", "resigns", "resignation", "steps down"),
    "pledge": ("pledge", "pledged"),
    "order_win": ("order win", "wins order", "bags order", "new order"),
    "buyback": ("buyback",),
    "dividend": ("dividend",),
    "default": ("default", "insolvency"),
}


def _hits(text: str, words: set[str]) -> int:
    return sum(1 for word in words if re.search(rf"\b{re.escape(word)}\b", text))


def score_headline(title: str) -> tuple[float, list[str]]:
    text = (title or "").lower()
    positive = _hits(text, POSITIVE)
    negative = _hits(text, NEGATIVE)
    total = positive + negative
    score = (positive - negative) / total if total else 0.0

    events = []
    for name, phrases in EVENTS.items():
        if any(re.search(rf"\b{re.escape(phrase)}\b", text) for phrase in phrases):
            events.append(name)
    return round(score, 3), events


def summarize(symbol: str, days: int = 7, persist: bool = True) -> dict:
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    frame = query(
        """
        SELECT published_at, title, sentiment, events
        FROM news_items
        WHERE upper(symbol) = ? AND published_at >= ?
        ORDER BY published_at DESC
        """,
        [symbol.upper(), cutoff],
    )
    if frame.is_empty():
        return {
            "symbol": symbol.upper(),
            "score": None,
            "label": "no news",
            "items": 0,
            "events": {},
            "headlines": [],
        }

    rows = frame.to_dicts()
    now = dt.datetime.now()
    weighted = 0.0
    weight_total = 0.0
    event_counts: Counter[str] = Counter()

    for row in rows:
        published = row["published_at"]
        age_days = max((now - published).total_seconds() / 86400.0, 0.0)
        weight = math.exp(-age_days / 3.0)
        value = row.get("sentiment") or 0.0
        weighted += value * weight
        weight_total += weight
        for event in (row.get("events") or "").split(","):
            if event:
                event_counts[event] += 1

    score = weighted / weight_total if weight_total else 0.0
    label = "positive" if score >= 0.2 else "negative" if score <= -0.2 else "neutral"

    if persist:
        con = init_db()
        try:
            con.execute(
                """
                INSERT OR REPLACE INTO sentiment_daily
                    (symbol, as_of, score, items, label, events)
                VALUES (?,?,?,?,?,?)
                """,
                [
                    symbol.upper(),
                    dt.date.today(),
                    round(score, 3),
                    len(rows),
                    label,
                    ",".join(event_counts),
                ],
            )
        finally:
            con.close()

    return {
        "symbol": symbol.upper(),
        "score": round(score, 3),
        "label": label,
        "items": len(rows),
        "events": dict(event_counts),
        "headlines": rows[:6],
    }
