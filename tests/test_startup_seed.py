"""The curated startup seed must ship with the package, not the local data dir."""

from __future__ import annotations

import csv

from sm.importers.startup_list import DEFAULT


def test_seed_is_packaged():
    assert DEFAULT.is_file(), f"missing packaged seed: {DEFAULT}"


def test_seed_has_required_columns_and_rows():
    with DEFAULT.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    assert {"symbol", "company", "sector", "note"} <= set(reader.fieldnames or [])
    assert rows
    assert all(row["symbol"].strip() for row in rows)
