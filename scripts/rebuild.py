"""Re-run FIFO matching for an account."""

from __future__ import annotations

import sys

from sm.db import init_db
from sm.importers.zerodha import rebuild_lots

account = sys.argv[1] if len(sys.argv) > 1 else "zerodha"
con = init_db()
try:
    print(rebuild_lots(con, account))
finally:
    con.close()
