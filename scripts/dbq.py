"""Run one read-only SQL query against the warehouse.

Usage: uv run python scripts/dbq.py "SELECT ..."
"""

from __future__ import annotations

import sys

import polars as pl

from sm.db import query

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

pl.Config.set_tbl_rows(60)
pl.Config.set_tbl_width_chars(200)

if len(sys.argv) < 2:
    raise SystemExit('usage: python scripts/dbq.py "SELECT ..."')

print(query(sys.argv[1]))
