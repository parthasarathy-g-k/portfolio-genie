"""Replay a pre-split tradebook row against its post-split ISIN.

Some broker exports keep the old ISIN and the pre-split quantity after a split.
This rewrites matching transactions onto the new ISIN and re-runs FIFO lots.

Usage:
    uv run python scripts/dev/fix_pre_split_isin.py OLD_ISIN NEW_ISIN RATIO [ACCOUNT]

Example (1:10 split):
    uv run python scripts/dev/fix_pre_split_isin.py INF...OLD INF...NEW 10 zerodha
"""

from __future__ import annotations

import sys

from sm.db import init_db
from sm.importers.zerodha import rebuild_lots


def main() -> int:
    if len(sys.argv) < 4:
        raise SystemExit(
            "usage: python scripts/dev/fix_pre_split_isin.py OLD_ISIN NEW_ISIN RATIO [ACCOUNT]"
        )
    old_isin, new_isin = sys.argv[1].upper(), sys.argv[2].upper()
    ratio = float(sys.argv[3])
    if ratio <= 0:
        raise SystemExit("RATIO must be positive (e.g. 10 for a 1:10 split)")
    account = sys.argv[4] if len(sys.argv) > 4 else "zerodha"

    con = init_db()
    try:
        con.execute(
            "DELETE FROM transactions WHERE txn_id LIKE ?",
            [f"OPEN:{account}:{new_isin}%"],
        )
        updated = con.execute(
            """
            UPDATE transactions
            SET isin = ?, quantity = quantity * ?, price = price / ?
            WHERE isin = ?
            """,
            [new_isin, ratio, ratio, old_isin],
        ).fetchone()
        print(f"updated rows ({old_isin} -> {new_isin}):", updated)
        print(rebuild_lots(con, account))
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
