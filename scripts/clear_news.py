"""Delete stored headlines for one symbol, then re-ingest cleanly.

Usage: uv run python scripts/clear_news.py EXAMPLE
"""

from __future__ import annotations

import sys

from sm.db import init_db

if len(sys.argv) < 2:
    raise SystemExit("usage: python scripts/clear_news.py SYMBOL")

symbol = sys.argv[1].upper()
con = init_db()
try:
    deleted = con.execute("DELETE FROM news_items WHERE upper(symbol) = ?", [symbol]).fetchone()
finally:
    con.close()
print(f"cleared news for {symbol}")
