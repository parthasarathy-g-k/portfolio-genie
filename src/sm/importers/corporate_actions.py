"""Corporate actions and dividends.

CSV columns (aliases accepted):
  symbol/isin, ex_date, type, ratio, amount

  type = SPLIT | BONUS | DIVIDEND
  ratio (SPLIT)   = new shares / old shares         e.g. 10:1 -> 10
  ratio (BONUS)   = resulting shares / held shares  e.g. 1:1 -> 2
  amount (DIVIDEND) = rupees per share

Splits/bonuses are applied to open lots before the first transaction on or
after the ex-date. Dividends are recorded for the quantity actually held.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from ..db import init_db

_ALIASES = {
    "symbol": ("symbol", "instrument", "tradingsymbol", "scrip"),
    "isin": ("isin",),
    "ex_date": ("ex_date", "date", "exdate", "ex-date"),
    "action_type": ("type", "action", "action_type", "purpose"),
    "ratio": ("ratio", "factor", "multiplier"),
    "amount": ("amount", "dividend", "dividend_per_share", "amount_per_share"),
    "source": ("source",),
}


def _norm(header: str) -> str:
    return (
        header.strip()
        .lower()
        .replace("\ufeff", "")
        .replace(" ", "_")
        .replace(".", "")
        .replace("-", "_")
    )


def _read(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        mapping = {}
        for raw in reader.fieldnames or []:
            key = _norm(raw)
            for canonical, aliases in _ALIASES.items():
                if key in aliases:
                    mapping[raw] = canonical
                    break
        rows = []
        for raw_row in reader:
            row = {mapping[k]: (v or "").strip() for k, v in raw_row.items() if k in mapping}
            if row.get("symbol") or row.get("isin"):
                rows.append(row)
        return rows


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_ratio(text: str | None, action_type: str) -> float | None:
    """'10:1' / '10/1' / '10' -> multiplier in current-share terms."""
    if not text:
        return None
    cleaned = text.strip().replace(" ", "")
    a, b = (1.0, 1.0)
    if ":" in cleaned or "/" in cleaned:
        sep = ":" if ":" in cleaned else "/"
        left, right = cleaned.split(sep, 1)
        try:
            a, b = float(left), float(right)
        except ValueError:
            return None
    else:
        try:
            value = float(cleaned)
        except ValueError:
            return None
        # A bare number for BONUS is the extra-shares ratio.
        return value + 1.0 if action_type == "BONUS" else value

    if b == 0:
        return None
    multiplier = a / b
    return multiplier + 1.0 if action_type == "BONUS" else multiplier


def import_actions(path: str | Path) -> dict:
    path = Path(path)
    rows = _read(path)
    records = []
    skipped = 0
    for row in rows:
        symbol = (row.get("symbol") or "").upper()
        isin = row.get("isin") or (f"NSE:{symbol}" if symbol else "")
        ex_date = _date(row.get("ex_date"))
        raw_type = (row.get("action_type") or "").upper()
        if any(token in raw_type for token in ("DIV", "DIVIDEND")):
            action = "DIVIDEND"
        elif "BONUS" in raw_type:
            action = "BONUS"
        elif any(token in raw_type for token in ("SPLIT", "SUB-DIV", "SUBDIV")):
            action = "SPLIT"
        else:
            skipped += 1
            continue
        if not isin or not ex_date:
            skipped += 1
            continue

        ratio = None
        amount = None
        if action == "DIVIDEND":
            try:
                amount = float((row.get("amount") or "").replace(",", ""))
            except ValueError:
                skipped += 1
                continue
        else:
            ratio = parse_ratio(row.get("ratio"), action)
            if not ratio or ratio <= 0:
                skipped += 1
                continue
        records.append(
            [isin, symbol, ex_date, action, ratio, amount, row.get("source") or path.name]
        )

    if not records:
        raise ValueError(f"{path.name}: no valid corporate actions (skipped {skipped})")

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO corporate_actions
                (isin, symbol, ex_date, action_type, ratio, amount, source)
            VALUES (?,?,?,?,?,?,?)
            """,
            records,
        )
    finally:
        con.close()
    return {"file": path.name, "rows": len(records), "skipped": skipped}
