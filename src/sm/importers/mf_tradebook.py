"""Zerodha MF tradebook import and money-weighted return."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from ..db import init_db
from . import mf as mf_importer
from .zerodha_xlsx import _isin_to_code


def import_file(path: str | Path, account: str = "zerodha-mf") -> dict:
    path = Path(path)
    frame = pd.read_csv(path)
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])

    con = init_db()
    try:
        by_isin = _isin_to_code(con)
        records = []
        unmatched = []
        for _, row in frame.iterrows():
            isin = str(row.get("isin", "")).strip()
            matched = by_isin.get(isin)
            if matched is None:
                unmatched.append(isin)
                continue
            scheme_name, scheme_code = matched
            side = "BUY" if str(row.get("trade_type", "")).upper().startswith("B") else "SELL"
            units = float(row["quantity"])
            nav = float(row["price"])
            records.append(
                [
                    f"MF:{row.get('trade_id')}",
                    account,
                    scheme_code,
                    scheme_name,
                    row["trade_date"].date(),
                    side,
                    units,
                    nav,
                    units * nav,
                    path.name,
                ]
            )

        if records:
            con.executemany(
                """
                INSERT OR REPLACE INTO mf_transactions
                    (txn_id, account, scheme_code, scheme_name, trade_date,
                     side, units, nav, amount, source)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                records,
            )
    finally:
        con.close()

    return {"file": path.name, "rows": len(records), "unmatched": unmatched}


def xirr(account: str | None = None) -> dict:
    from ..portfolio.xirr import xirr as compute_xirr

    con = init_db()
    try:
        sql = "SELECT trade_date, side, amount FROM mf_transactions"
        params: list = []
        if account:
            sql += " WHERE account = ?"
            params.append(account)
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()

    if not rows:
        raise ValueError("no MF transactions — import an MF tradebook")

    flows = [
        (day, -float(amount) if side == "BUY" else float(amount)) for day, side, amount in rows
    ]
    current = sum(item["value"] for item in mf_importer.valuation(account))
    flows.append((dt.date.today(), current))
    rate = compute_xirr(flows)
    invested = sum(float(amount) for _, side, amount in rows if side == "BUY")
    return {
        "xirr": rate,
        "invested": invested,
        "current": current,
        "transactions": len(rows),
    }
