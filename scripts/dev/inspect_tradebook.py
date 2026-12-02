"""Inspect broker tradebook CSV/XLSX files.

Usage: uv run python scripts/dev/inspect_tradebook.py PATH [PATH ...]
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd


def inspect(path: Path) -> None:
    print("\n" + "=" * 90)
    print(path.name, "exists:", path.exists())
    if not path.exists():
        return
    digest = hashlib.sha1(path.read_bytes()).hexdigest()[:12]
    print("sha1:", digest, "bytes:", path.stat().st_size)
    if path.suffix.lower() == ".csv":
        frame = pd.read_csv(path, nrows=8)
        rows = sum(1 for _ in path.open(encoding="utf-8", errors="ignore")) - 1
        print("rows in file:", rows)
    else:
        frame = pd.read_excel(path, nrows=8)
    print("columns:", list(frame.columns))
    print(frame.to_string(max_cols=12))


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/dev/inspect_tradebook.py PATH [PATH ...]")
    for raw in sys.argv[1:]:
        inspect(Path(raw).expanduser())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
