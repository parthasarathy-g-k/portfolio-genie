"""US sleeve allocation: ERC across held names, single-name cap, USD deltas."""

from __future__ import annotations

import pandas as pd

from ..db import query
from ..importers import indmoney
from . import allocation


def build(
    single_cap: float = 0.15,
    max_positions: int = 20,
    min_weight: float = 0.01,
) -> dict:
    positions = indmoney.summary()
    if not positions:
        raise ValueError("no US positions — run `sm import indmoney FILE`")

    symbols = [row["symbol"].upper() for row in positions]
    frame = query(
        """
        SELECT symbol, trade_date, close FROM prices_history
        WHERE isin LIKE 'US:%' ORDER BY trade_date
        """
    )
    if frame.is_empty():
        raise ValueError("no US price history — run `sm ingest us-prices`")

    df = frame.to_pandas()
    df = df[df["symbol"].isin(symbols)]
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    pivot = df.pivot_table(
        index="trade_date", columns="symbol", values="close", aggfunc="last"
    ).sort_index()
    pivot = pivot.tail(253)
    pivot = pivot.dropna(axis=1, thresh=int(0.6 * len(pivot)))
    if pivot.empty:
        raise ValueError("not enough US price history")

    returns = pivot.pct_change().dropna()
    vols = (returns.std() * (252**0.5)).to_dict()
    base = allocation.erc_weights(returns)

    constraints = allocation.Constraints(
        single_cap=single_cap,
        sector_cap=1.0,
        cash_floor=0.0,
        min_weight=min_weight,
        max_positions=max_positions,
    )
    weights = allocation.apply_constraints(
        base, {symbol: "US" for symbol in base}, constraints, deploy=1.0
    )
    metrics = allocation.risk_metrics(weights, returns, 1.0)

    total = sum(row["value"] for row in positions)
    by_symbol = {row["symbol"].upper(): row for row in positions}
    current = {row["symbol"].upper(): (row["value"] / total) if total else 0.0 for row in positions}

    rows = []
    for symbol in set(weights) | set(current):
        row = by_symbol.get(symbol, {})
        target = weights.get(symbol, 0.0)
        cur = current.get(symbol, 0.0)
        rows.append(
            {
                "symbol": symbol,
                "name": row.get("name", symbol),
                "vol": vols.get(symbol),
                "target": target,
                "current": cur,
                "delta": target - cur,
                "value": target * total,
                "current_value": row.get("value", 0.0),
            }
        )
    rows.sort(key=lambda item: item["target"], reverse=True)

    return {
        "positions": rows,
        "total": total,
        "metrics": metrics,
        "excluded": sorted(symbol for symbol in current if symbol not in weights),
    }
