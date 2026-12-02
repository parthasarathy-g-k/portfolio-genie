"""Probe news, congress and US awards APIs without touching the database.

Uses placeholder instruments so the script is safe to publish. Replace the
symbols/names locally when probing a specific company.
"""

from __future__ import annotations

from sm.connectors import congress, news, usaspending

try:
    items = news.fetch_symbol("EXAMPLE", "Example Corp", days=7)
    print(f"news EXAMPLE: {len(items)} items", flush=True)
    if items:
        sample = {k: str(items[0].get(k))[:60] for k in list(items[0])[:5]}
        print("  sample:", sample, flush=True)
except Exception as exc:  # noqa: BLE001
    print(f"news ERR: {type(exc).__name__}: {exc}", flush=True)

try:
    trades = congress.fetch("USEXAMPLE", limit=20)
    print(f"congress USEXAMPLE: {len(trades)} trades", flush=True)
    if trades:
        print("  sample:", str(trades[0])[:220], flush=True)
except Exception as exc:  # noqa: BLE001
    print(f"congress ERR: {type(exc).__name__}: {exc}", flush=True)

try:
    awards = usaspending.fetch("Example Corp", years=3, limit=10)
    print(f"awards Example Corp: {len(awards)} rows", flush=True)
    if awards:
        print("  sample:", str(awards[0])[:220], flush=True)
except Exception as exc:  # noqa: BLE001
    print(f"awards ERR: {type(exc).__name__}: {exc}", flush=True)
