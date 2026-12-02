"""Fund sleeve allocation.

ERC across fund NAV histories, category caps, and a single-fund cap. No regime
scalar: a debt or gold fund is not an equity position, so scaling the whole
sleeve by the equity regime would be wrong.
"""

from __future__ import annotations

import pandas as pd

from ..db import query
from ..importers import mf as mf_importer
from . import allocation


def build(
    single_cap: float = 0.20,
    category_cap: float = 0.60,
    max_funds: int = 12,
    min_weight: float = 0.02,
) -> dict:
    holdings = mf_importer.valuation()
    if not holdings:
        raise ValueError("no fund positions — import a holdings file first")

    codes = [row["scheme_code"] for row in holdings]
    placeholders = ",".join("?" for _ in codes)
    frame = query(
        f"""
        SELECT scheme_code, nav_date, nav, category
        FROM mf_nav
        WHERE scheme_code IN ({placeholders})
        ORDER BY nav_date
        """,
        codes,
    )
    if frame.is_empty():
        raise ValueError("no NAV history — run `sm ingest mf-history`")

    df = frame.to_pandas()
    df["nav_date"] = pd.to_datetime(df["nav_date"])
    pivot = df.pivot_table(
        index="nav_date", columns="scheme_code", values="nav", aggfunc="last"
    ).sort_index()
    pivot = pivot.tail(253)
    pivot = pivot.dropna(axis=1, thresh=int(0.6 * len(pivot)))
    if pivot.empty:
        raise ValueError("not enough overlapping NAV history")

    returns = pivot.pct_change().dropna()
    if len(returns) < 60:
        raise ValueError("need at least 60 NAV observations")

    vols = (returns.std() * (252**0.5)).to_dict()
    base = allocation.erc_weights(returns)
    if not base:
        base = {code: 1.0 for code in returns.columns}

    categories = {}
    for row in df.drop_duplicates("scheme_code", keep="last").to_dict("records"):
        category = row.get("category")
        if not isinstance(category, str) or not category.strip():
            category = "Fund"
        categories[str(row["scheme_code"])] = category
    sectors = {code: categories.get(code, "Fund") for code in base}

    constraints = allocation.Constraints(
        single_cap=single_cap,
        sector_cap=category_cap,
        cash_floor=0.0,
        min_weight=min_weight,
        max_positions=max_funds,
    )
    weights = allocation.apply_constraints(base, sectors, constraints, deploy=1.0)
    metrics = allocation.risk_metrics(weights, returns, 1.0)

    total_value = sum(row["value"] for row in holdings)
    current = {
        row["scheme_code"]: (row["value"] / total_value) if total_value else 0.0 for row in holdings
    }
    by_code = {row["scheme_code"]: row for row in holdings}

    rows = []
    for code in set(weights) | set(current):
        row = by_code.get(code, {})
        target = weights.get(code, 0.0)
        cur = current.get(code, 0.0)
        rows.append(
            {
                "scheme_code": code,
                "scheme_name": row.get("scheme_name", code),
                "category": categories.get(code, "-"),
                "vol": vols.get(code),
                "target": target,
                "current": cur,
                "delta": target - cur,
                "value": target * total_value,
                "current_value": row.get("value", 0.0),
            }
        )

    rows.sort(key=lambda item: item["target"], reverse=True)
    return {
        "funds": rows,
        "total_value": total_value,
        "metrics": metrics,
        "excluded": [code for code in current if code not in weights],
    }
