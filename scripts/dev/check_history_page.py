"""Replicate the History page's data prep without Streamlit.

Usage: uv run python scripts/dev/check_history_page.py [SYMBOL] [DAYS]
"""

from __future__ import annotations

import sys

import pandas as pd

from sm.research import events


def main() -> int:
    symbol = sys.argv[1] if len(sys.argv) > 1 else "EXAMPLE"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 20

    items = events.symbol_history(symbol, days)
    records = []
    for item in items:
        event, measured = item["event"], item["reaction"]
        if measured is None:
            continue
        records.append(
            {
                "date": event["event_date"],
                "category": event.get("category"),
                "car": round(measured["car"] * 100, 2),
                "raw": round(measured["raw"] * 100, 2),
                "nifty": round(measured["benchmark"] * 100, 2),
            }
        )
    frame = pd.DataFrame(records)
    print("records:", len(frame))
    print(frame.head(3).to_string(index=False))
    chart = frame.sort_values("date").set_index("date")["car"]
    print("chart points:", len(chart))

    summary = frame.groupby("category")["car"].agg(events="count", mean_car="mean").reset_index()
    print(summary.to_string(index=False))

    upcoming = sorted(
        events.upcoming(30), key=lambda row: (events.priority(row), row["event_date"])
    )
    up = pd.DataFrame(
        [
            {
                "date": row["event_date"],
                "category": row.get("category"),
                "symbol": row.get("symbol") or "market",
                "title": row.get("title"),
            }
            for row in upcoming[:40]
        ]
    )
    print("upcoming:", len(up))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
