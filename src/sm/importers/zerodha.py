"""Zerodha Console CSV import.

Two inputs, both plain exports — no API key, no daily login:

1. Tradebook (Console -> Reports -> Tradebook)
   symbol,isin,trade_date,exchange,segment,series,trade_type,quantity,price,trade_id,...
   This is the source of truth for lots, FIFO, and tax treatment.

2. Holdings snapshot (Console -> Portfolio -> Holdings -> download)
   Instrument,Qty.,Avg. cost,LTP,Cur. val,P&L,...
   Fallback only: it has no buy dates, so holding period is UNKNOWN.

Splits and bonuses are NOT in the tradebook. Until corporate actions are
applied, a sell larger than the tracked quantity is reported as unallocated
rather than silently guessed.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
from collections import defaultdict, deque
from pathlib import Path

from ..db import init_db

_ALIASES = {
    "symbol": ("symbol", "instrument", "tradingsymbol", "scrip", "stock"),
    "isin": ("isin",),
    "trade_date": ("trade_date", "date", "order_execution_time", "execution_date"),
    "side": ("trade_type", "side", "transaction_type", "type"),
    "quantity": ("quantity", "qty", "net_qty", "qty_available"),
    "price": ("price", "avg_cost", "average_cost", "avg_price", "avg_cost_price"),
    "exchange": ("exchange",),
    "segment": ("segment",),
    "series": ("series",),
    "order_id": ("order_id",),
    "trade_id": ("trade_id", "tradeid"),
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


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path.name}: no header row")
        mapping = {}
        for raw in reader.fieldnames:
            key = _norm(raw)
            for canonical, aliases in _ALIASES.items():
                if key in aliases:
                    mapping[raw] = canonical
                    break
        rows = []
        for raw_row in reader:
            row = {mapping[k]: (v or "").strip() for k, v in raw_row.items() if k in mapping}
            if row.get("symbol"):
                rows.append(row)
        return rows


def _number(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.replace(",", "").replace("₹", "").strip()
    if cleaned in {"", "-"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return dt.datetime.fromisoformat(text).date()
    except ValueError:
        return None


def _txn_id(row: dict[str, str], symbol: str, side: str, qty: float, day: dt.date) -> str:
    if row.get("trade_id"):
        return f"Z:{row['trade_id']}"
    seed = "|".join(
        [symbol, side, f"{qty:.6f}", day.isoformat(), row.get("order_id", ""), row.get("price", "")]
    )
    return "Z:h:" + hashlib.sha1(seed.encode()).hexdigest()[:20]


def import_tradebook(path: str | Path, account: str = "zerodha") -> dict:
    path = Path(path)
    rows = _read_rows(path)
    if not rows:
        raise ValueError(f"{path.name}: no rows recognised as a tradebook")

    records = []
    skipped = 0
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        side_raw = (row.get("side") or "").strip().upper()
        side = "BUY" if side_raw.startswith("B") else "SELL" if side_raw.startswith("S") else ""
        qty = _number(row.get("quantity"))
        price = _number(row.get("price"))
        day = _date(row.get("trade_date"))
        if not symbol or not side or not qty or price is None or day is None:
            skipped += 1
            continue
        isin = (row.get("isin") or "").strip() or f"NSE:{symbol}"
        txn = _txn_id(row, symbol, side, qty, day)
        records.append(
            [
                txn,
                account,
                isin,
                symbol,
                day,
                side,
                qty,
                price,
                row.get("exchange", ""),
                row.get("segment", ""),
                row.get("series", ""),
                row.get("order_id", ""),
                path.name,
            ]
        )

    if not records:
        raise ValueError(f"{path.name}: no valid buy/sell rows (skipped {skipped})")

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR IGNORE INTO transactions
                (txn_id, account, isin, symbol, trade_date, side, quantity, price,
                 exchange, segment, series, order_id, raw_file)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            records,
        )
        stats = rebuild_lots(con, account)
        con.execute(
            "INSERT INTO data_health (dataset, rows, max_date, status, note) VALUES (?,?,?,?,?)",
            ["transactions", len(records), max(r[4] for r in records), "ok", path.name],
        )
    finally:
        con.close()

    return {"file": path.name, "rows": len(records), "skipped": skipped, **stats}


def import_holdings(path: str | Path, account: str = "zerodha") -> dict:
    path = Path(path)
    rows = _read_rows(path)
    lots = []
    skipped = 0
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        qty = _number(row.get("quantity"))
        price = _number(row.get("price"))
        if not symbol or not qty or qty <= 0 or price is None:
            skipped += 1
            continue
        isin = (row.get("isin") or "").strip() or f"NSE:{symbol}"
        lots.append(
            [
                f"SNAP:{account}:{isin}",
                account,
                isin,
                symbol,
                None,
                qty,
                qty,
                price,
                "zerodha_holdings",
            ]
        )
    if not lots:
        raise ValueError(f"{path.name}: no holdings rows recognised")

    con = init_db()
    try:
        # Snapshot replaces only previous snapshots; tradebook lots are untouched.
        con.execute("DELETE FROM lots WHERE account = ? AND source = 'zerodha_holdings'", [account])
        con.executemany(
            """
            INSERT INTO lots (lot_id, account, isin, symbol, buy_date, quantity, remaining, price, source)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            lots,
        )
    finally:
        con.close()
    return {"file": path.name, "lots": len(lots), "skipped": skipped}


def rebuild_lots(con, account: str) -> dict:
    """Replay actions + executions chronologically; FIFO-match; rewrite state.

    Actions are applied before any transaction on the same date: holding on the
    ex-date does not entitle you, holding the day before does.
    """
    con.execute("DELETE FROM lots WHERE account = ?", [account])
    con.execute("DELETE FROM realized WHERE account = ?", [account])
    con.execute("DELETE FROM dividends WHERE account = ?", [account])

    txns = con.execute(
        """
        SELECT txn_id, isin, symbol, trade_date, side, quantity, price
        FROM transactions
        WHERE account = ?
        ORDER BY trade_date, CASE WHEN side = 'BUY' THEN 0 ELSE 1 END, txn_id
        """,
        [account],
    ).fetchall()

    actions = con.execute(
        """
        SELECT isin, symbol, ex_date, action_type, ratio, amount, source
        FROM corporate_actions
        """
    ).fetchall()

    events: list[tuple] = [(a[2], 0, "ACTION", a) for a in actions]
    events += [(t[3], 1, "TXN", t) for t in txns]
    events.sort(key=lambda event: (event[0], event[1]))

    books: dict[str, deque] = defaultdict(deque)
    open_lots: list[list] = []
    closed: list[list] = []
    dividends: list[list] = []
    unallocated = 0.0

    for _, _, kind, payload in events:
        if kind == "ACTION":
            isin, symbol, ex_date, action_type, ratio, amount, source = payload
            book = books.get(isin)
            if not book:
                continue
            if action_type in {"SPLIT", "BONUS"} and ratio:
                factor = float(ratio)
                for lot in book:
                    lot["qty"] *= factor
                    lot["remaining"] *= factor
                    lot["price"] /= factor
            elif action_type == "DIVIDEND" and amount:
                held = sum(lot["remaining"] for lot in book)
                if held > 1e-9:
                    dividends.append(
                        [
                            account,
                            isin,
                            symbol,
                            ex_date,
                            held,
                            float(amount),
                            held * float(amount),
                            source,
                        ]
                    )
            continue

        txn_id, isin, symbol, trade_date, side, qty, price = payload
        qty = float(qty)
        price = float(price)
        if side == "BUY":
            books[isin].append(
                {
                    "lot_id": f"{txn_id}:L",
                    "date": trade_date,
                    "qty": qty,
                    "remaining": qty,
                    "price": price,
                }
            )
            continue

        left = qty
        while left > 1e-9 and books[isin]:
            lot = books[isin][0]
            matched = min(left, lot["remaining"])
            days = (trade_date - lot["date"]).days if lot["date"] else None
            term = "UNKNOWN" if days is None else ("LONG" if days >= 365 else "SHORT")
            closed.append(
                [
                    txn_id,
                    lot["lot_id"],
                    account,
                    isin,
                    symbol,
                    trade_date,
                    lot["date"],
                    matched,
                    lot["price"],
                    price,
                    (price - lot["price"]) * matched,
                    days,
                    term,
                ]
            )
            lot["remaining"] -= matched
            left -= matched
            if lot["remaining"] <= 1e-9:
                books[isin].popleft()
        unallocated += max(left, 0)

    symbols = {t[1]: t[2] for t in txns}
    for isin, book in books.items():
        for lot in book:
            if lot["remaining"] > 1e-9:
                open_lots.append(
                    [
                        lot["lot_id"],
                        account,
                        isin,
                        symbols.get(isin, ""),
                        lot["date"],
                        lot["qty"],
                        lot["remaining"],
                        lot["price"],
                        "zerodha_tradebook",
                    ]
                )

    if open_lots:
        con.executemany(
            """
            INSERT OR REPLACE INTO lots
                (lot_id, account, isin, symbol, buy_date, quantity, remaining, price, source)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            open_lots,
        )
    if closed:
        con.executemany(
            """
            INSERT OR REPLACE INTO realized
                (sell_txn_id, lot_id, account, isin, symbol, sell_date, buy_date, quantity,
                 buy_price, sell_price, pnl, holding_days, term)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            closed,
        )
    if dividends:
        con.executemany(
            """
            INSERT OR REPLACE INTO dividends
                (account, isin, symbol, ex_date, quantity, amount_per_share,
                 gross_amount, source)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            dividends,
        )

    return {
        "transactions": len(txns),
        "open_lots": len(open_lots),
        "closed_matches": len(closed),
        "dividends": len(dividends),
        "unallocated_qty": round(unallocated, 4),
    }
