"""Summarise tradebook coverage.

Usage: uv run python scripts/dev/summary_tradebook.py PATH [PATH ...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def summarise(path: Path) -> None:
    frame = pd.read_csv(path)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame["amount"] = frame["quantity"] * frame["price"]
    print("\n" + "=" * 80)
    print(path.name, "rows:", len(frame))
    print("dates:", frame["trade_date"].min().date(), "->", frame["trade_date"].max().date())
    print(frame["trade_type"].value_counts().to_dict())
    print("symbols:", sorted(frame["symbol"].unique()))
    print(
        "buy amount:",
        round(frame.loc[frame["trade_type"].str.upper() == "BUY", "amount"].sum(), 2),
    )
    print(
        "sell amount:",
        round(frame.loc[frame["trade_type"].str.upper() == "SELL", "amount"].sum(), 2),
    )
    print("\nper symbol (net qty):")
    signed = frame.apply(
        lambda row: (
            row["quantity"] if str(row["trade_type"]).upper() == "BUY" else -row["quantity"]
        ),
        axis=1,
    )
    print(
        frame.assign(signed=signed)
        .groupby("symbol")["signed"]
        .sum()
        .sort_values(ascending=False)
        .to_string()
    )


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/dev/summary_tradebook.py PATH [PATH ...]")
    for raw in sys.argv[1:]:
        summarise(Path(raw).expanduser())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
