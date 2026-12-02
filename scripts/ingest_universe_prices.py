"""Download price history for a stored index in large batches.

yfinance is flaky on this connection, so this retries anything that came back
empty, twice, in smaller batches before giving up.
"""

from __future__ import annotations

import sys

from sm.connectors import yahoo
from sm.db import query


def missing(index: str) -> list[str]:
    frame = query(
        """
        SELECT c.symbol
        FROM index_constituents c
        LEFT JOIN (SELECT DISTINCT symbol FROM prices_history) p
          ON upper(p.symbol) = upper(c.symbol)
        WHERE upper(c.index_name) = ? AND p.symbol IS NULL
        ORDER BY c.symbol
        """,
        [index.upper()],
    )
    return [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []


def main() -> int:
    index = sys.argv[1] if len(sys.argv) > 1 else "NIFTY 500"
    period = sys.argv[2] if len(sys.argv) > 2 else "3y"
    market = sys.argv[3] if len(sys.argv) > 3 else "IN"

    todo = missing(index)
    print(f"{index}: {len(todo)} symbols without prices", flush=True)

    for attempt, (chunk, batch_size) in enumerate(
        (("first", 20), ("retry", 10), ("final", 5)), start=1
    ):
        if not todo:
            break
        print(f"\n{attempt}/{3} {chunk} pass: {len(todo)} symbols", flush=True)
        try:
            yahoo.ingest_many(todo, period=period, market=market, chunk_size=batch_size)
        except ValueError as exc:
            # A pass that is entirely delisted names is not a failure.
            print(f"  pass produced no rows: {exc}", flush=True)
        todo = missing(index)
        print(f"  still missing: {len(todo)}", flush=True)

    if todo:
        print("\nstill missing after retries:", ", ".join(todo), flush=True)
    else:
        print("\nall symbols have price history", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
