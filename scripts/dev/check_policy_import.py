"""Check why policy rows were skipped and summarise what landed.

Usage: uv run python scripts/dev/check_policy_import.py [CSV_PATH]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from sm.db import query


def main() -> int:
    path = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path("policy_events.csv")
    if not path.exists():
        raise SystemExit(f"policy CSV not found: {path}")

    df = pd.read_csv(path, dtype=str)
    print("raw rows:", len(df))
    print("null symbol:", df["symbol"].isna().sum())
    print("blank symbol:", (df["symbol"].fillna("").str.strip() == "").sum())
    print("null scheme:", df["scheme"].isna().sum())
    print("null date:", df["event_date"].isna().sum())
    print("\nsample null-symbol notes:")
    print(
        df[df["symbol"].isna()][["scheme", "event_type", "note"]]
        .head(12)
        .to_string(max_colwidth=120)
    )

    print("\nimported policy rows:", query("SELECT count(*) AS n FROM policy_events").to_dicts())
    print("\ntop symbols by policy events:")
    print(
        query(
            """
            SELECT symbol, count(*) AS events, sum(amount) AS total
            FROM policy_events GROUP BY symbol ORDER BY events DESC LIMIT 20
            """
        )
    )
    print("\ntop schemes:")
    print(
        query(
            """
            SELECT scheme, count(*) AS events, sum(amount) AS total
            FROM policy_events GROUP BY scheme ORDER BY events DESC LIMIT 15
            """
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
