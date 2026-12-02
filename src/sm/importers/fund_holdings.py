"""Import fund portfolio holdings for overlap analysis.

CSV columns: scheme_code or scheme_name, stock_symbol, weight, as_of
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from ..db import init_db
from .mf import catalogue, match_scheme


def _date(value) -> dt.date:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return dt.date.today()
    if isinstance(value, (dt.date, dt.datetime)):
        return value.date() if isinstance(value, dt.datetime) else value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return dt.date.today()


def import_file(path: str | Path) -> dict:
    path = Path(path)
    frame = pd.read_csv(path)
    frame.columns = [str(column).strip().lower() for column in frame.columns]

    con = init_db()
    try:
        # Use the write connection directly: opening a separate read-only
        # connection to the same DuckDB file raises a configuration error.
        by_code = [
            {"scheme_code": row[0], "scheme_name": row[1]}
            for row in con.execute("SELECT scheme_code, scheme_name FROM mf_positions").fetchall()
        ]
        names = {row["scheme_name"].lower(): row["scheme_code"] for row in by_code}
        cat = catalogue(con)

        records = []
        skipped = 0
        for _, row in frame.iterrows():
            code = str(row.get("scheme_code") or "").strip()
            name = str(row.get("scheme_name") or row.get("scheme") or "").strip()
            stock = (
                str(row.get("stock_symbol") or row.get("stock") or row.get("symbol") or "")
                .strip()
                .upper()
            )
            weight = row.get("weight")
            if not stock:
                skipped += 1
                continue
            try:
                weight_value = float(str(weight).replace("%", "").replace(",", ""))
            except (TypeError, ValueError):
                skipped += 1
                continue
            if weight_value > 1.5:
                weight_value /= 100.0
            if not code:
                code = names.get(name.lower(), "")
            if not code:
                guess, _, _ = match_scheme(name, cat)
                code = guess["code"] if guess else ""
            if not code:
                skipped += 1
                continue
            records.append(
                [
                    code,
                    _date(row.get("as_of")),
                    stock,
                    weight_value,
                    path.name,
                ]
            )

        if records:
            con.executemany(
                """
                INSERT OR REPLACE INTO fund_holdings
                    (scheme_code, as_of, stock_symbol, weight, source)
                VALUES (?,?,?,?,?)
                """,
                records,
            )
    finally:
        con.close()

    return {"file": path.name, "rows": len(records), "skipped": skipped}
