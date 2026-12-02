"""Deeper Excel dump: locate headers and detail rows.

Usage:
    uv run python scripts/dev/inspect_xlsx2.py PATH [SHEET ...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def dump_sheet(path: Path, sheet: str | int, skip: int = 15, limit: int = 45) -> None:
    frame = pd.read_excel(path, sheet_name=sheet, header=None)
    print(f"\n--- {sheet!r} shape={frame.shape}")
    for index, row in frame.iterrows():
        if index < skip:
            continue
        values = [str(value) for value in row.tolist() if pd.notna(value)]
        if values:
            print(index, " | ".join(values)[:220])
        if index > skip + limit:
            break


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/dev/inspect_xlsx2.py PATH [SHEET ...]")
    path = Path(sys.argv[1]).expanduser()
    print("=" * 100)
    print("FILE:", path, "exists:", path.exists())
    if not path.exists():
        return 1
    workbook = pd.ExcelFile(path)
    sheets = sys.argv[2:] or workbook.sheet_names
    for sheet in sheets:
        dump_sheet(path, sheet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
