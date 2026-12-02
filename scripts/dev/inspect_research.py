"""Inspect research CSVs against the expected schemas.

Usage:
    uv run python scripts/dev/inspect_research.py [DIR_OR_FILE ...]

With no arguments it looks for the standard research filenames in the current
directory.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

DEFAULT_FILES = {
    "policy": "policy_events.csv",
    "themes": "themes.csv",
    "smart_money": "smart_money.csv",
    "startups": "startup_deals.csv",
}


def inspect(label: str, path: Path) -> None:
    print("\n" + "=" * 90)
    print(label, "|", path, "| exists:", path.exists())
    if not path.exists():
        return
    frame = pd.read_csv(path, dtype=str)
    print("rows:", len(frame))
    print("columns:", list(frame.columns))
    print(frame.head(4).to_string(max_cols=14)[:2500])
    if "kind" in frame.columns:
        print("kind values:", frame["kind"].value_counts().to_dict())
    if "currency" in frame.columns:
        print("currency:", frame["currency"].value_counts().to_dict())
    if "exposure" in frame.columns:
        numeric = pd.to_numeric(frame["exposure"], errors="coerce")
        print("exposure range:", numeric.min(), numeric.max(), "nulls:", numeric.isna().sum())
    if "event_date" in frame.columns:
        dates = pd.to_datetime(frame["event_date"], errors="coerce")
        print("event_date range:", dates.min(), dates.max(), "unparsed:", dates.isna().sum())


def main() -> int:
    targets: list[tuple[str, Path]] = []
    if len(sys.argv) > 1:
        for raw in sys.argv[1:]:
            path = Path(raw).expanduser()
            if path.is_dir():
                targets.extend((stem, path / name) for stem, name in DEFAULT_FILES.items())
            else:
                targets.append((path.stem, path))
    else:
        targets = [(label, Path(name)) for label, name in DEFAULT_FILES.items()]
    for label, path in targets:
        inspect(label, path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
