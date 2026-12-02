"""Dump sheet names and previews for one or more Excel files.

Usage: uv run python scripts/dev/inspect_xlsx.py PATH [PATH ...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def preview(path: Path) -> None:
    print("\n" + "=" * 100)
    print("FILE:", path, "exists:", path.exists())
    if not path.exists():
        return
    try:
        workbook = pd.ExcelFile(path)
    except Exception as exc:  # noqa: BLE001 - a bad file should not stop the next one
        print("READ ERROR:", exc)
        return
    print("sheets:", workbook.sheet_names)
    for sheet in workbook.sheet_names[:6]:
        try:
            frame = workbook.parse(sheet, header=None, nrows=18)
        except Exception as exc:  # noqa: BLE001 - keep going across sheets
            print("  sheet", sheet, "ERR", exc)
            continue
        print(f"\n--- sheet {sheet!r} shape={frame.shape}")
        with pd.option_context("display.max_columns", 14, "display.width", 250):
            print(frame.to_string(max_cols=14))


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/dev/inspect_xlsx.py PATH [PATH ...]")
    for raw in sys.argv[1:]:
        preview(Path(raw).expanduser())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
