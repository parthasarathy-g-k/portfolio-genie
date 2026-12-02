"""Cross-sleeve risk: Indian equity, mutual funds, and US as three assets.

US returns are converted to INR so the covariance is in the currency you
actually spend.
"""

from __future__ import annotations

import pandas as pd

from ..db import query
from ..importers import indmoney
from ..importers import mf as mf_importer
from . import allocation


def _price_pivot(prefix: str, symbols: set[str]) -> pd.DataFrame | None:
    frame = query(
        """
        SELECT symbol, trade_date, close FROM prices_history
        WHERE isin LIKE ? ORDER BY trade_date
        """,
        [f"{prefix}%"],
    )
    if frame.is_empty():
        return None
    df = frame.to_pandas()
    df = df[df["symbol"].isin(symbols)]
    if df.empty:
        return None
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    pivot = df.pivot_table(
        index="trade_date", columns="symbol", values="close", aggfunc="last"
    ).sort_index()
    pivot = pivot.tail(253)
    pivot = pivot.ffill().dropna(axis=1, thresh=int(0.6 * len(pivot)))
    if pivot.empty:
        return None
    returns = pivot.pct_change()
    bad = [column for column in pivot.columns if (returns[column].abs() > 0.5).any()]
    if bad:
        pivot = pivot.drop(columns=bad)
    return pivot if not pivot.empty else None


def _weighted(pivot: pd.DataFrame, weights: dict[str, float]) -> pd.Series | None:
    returns = pivot.pct_change().dropna()
    series = pd.Series(weights).reindex(returns.columns).fillna(0.0)
    total = series.sum()
    if total <= 0 or returns.empty:
        return None
    series = series / total
    return (returns * series).sum(axis=1)


def build(single_cap: float = 0.60) -> dict:
    equity_weights = allocation.holdings() or {}
    fund_rows = mf_importer.valuation()
    us_rows = indmoney.summary()

    equity_value = allocation.holdings_total() or 0.0
    fund_value = sum(row["value"] for row in fund_rows)
    us_value_usd = sum(row["value"] for row in us_rows)

    fx_frame = query(
        "SELECT trade_date, value FROM macro_daily WHERE series = 'USDINR' ORDER BY trade_date"
    )
    if fx_frame.is_empty():
        raise ValueError("USD/INR history missing — run `sm ingest macro`")
    fx = fx_frame.to_pandas()
    fx["trade_date"] = pd.to_datetime(fx["trade_date"])
    usdinr = fx.set_index("trade_date")["value"].astype(float)

    us_value_inr = us_value_usd * float(usdinr.iloc[-1])

    equity_pivot = _price_pivot("NSE:", set(equity_weights))
    equity_returns = _weighted(equity_pivot, equity_weights) if equity_pivot is not None else None

    codes = [row["scheme_code"] for row in fund_rows]
    fund_returns = None
    if codes:
        placeholders = ",".join("?" for _ in codes)
        frame = query(
            f"""
            SELECT scheme_code, nav_date, nav FROM mf_nav
            WHERE scheme_code IN ({placeholders}) ORDER BY nav_date
            """,
            codes,
        )
        if not frame.is_empty():
            df = frame.to_pandas()
            df["nav_date"] = pd.to_datetime(df["nav_date"])
            pivot = df.pivot_table(
                index="nav_date", columns="scheme_code", values="nav", aggfunc="last"
            ).sort_index()
            # Coverage threshold must use the comparison window, not the full
            # 2013-onwards history.
            pivot = pivot.tail(253)
            pivot = pivot.dropna(axis=1, thresh=int(0.6 * len(pivot)))
            pivot = pivot.ffill().dropna()
            if not pivot.empty:
                weights = {row["scheme_code"]: row["value"] for row in fund_rows}
                fund_returns = _weighted(pivot, weights)

    us_weights = {row["symbol"].upper(): row["value"] for row in us_rows}
    us_pivot = _price_pivot("US:", set(us_weights))
    us_returns = None
    if us_pivot is not None:
        raw = _weighted(us_pivot, us_weights)
        if raw is not None:
            fx_returns = usdinr.pct_change()
            combined = pd.concat([raw.rename("usd"), fx_returns.rename("fx")], axis=1)
            combined = combined.dropna()
            us_returns = ((1.0 + combined["usd"]) * (1.0 + combined["fx"]) - 1.0).rename("us_inr")

    series = {}
    if equity_returns is not None:
        series["Indian equity"] = equity_returns
    if fund_returns is not None:
        series["Mutual funds"] = fund_returns
    if us_returns is not None:
        series["US holdings"] = us_returns
    if len(series) < 2:
        raise ValueError("need at least two sleeves with usable history")

    returns = pd.concat(series, axis=1, join="inner").dropna()
    if len(returns) < 60:
        raise ValueError("not enough overlapping history across sleeves")

    values = {
        "Indian equity": equity_value,
        "Mutual funds": fund_value,
        "US holdings": us_value_inr,
    }
    total = sum(values[sleeve] for sleeve in returns.columns)
    current = {sleeve: (values[sleeve] / total if total else 0.0) for sleeve in returns.columns}

    base = allocation.erc_weights(returns)
    constraints = allocation.Constraints(
        single_cap=single_cap,
        sector_cap=1.0,
        cash_floor=0.0,
        min_weight=0.0,
        max_positions=3,
    )
    targets = allocation.apply_constraints(
        base,
        {sleeve: sleeve for sleeve in base},
        constraints,
        deploy=1.0,
    )
    metrics = allocation.risk_metrics(targets, returns, 1.0)

    rows = []
    for sleeve in returns.columns:
        target = targets.get(sleeve, 0.0)
        cur = current.get(sleeve, 0.0)
        rows.append(
            {
                "sleeve": sleeve,
                "value": values[sleeve],
                "current": cur,
                "target": target,
                "delta": target - cur,
                "vol": float(returns[sleeve].std() * (252**0.5)),
            }
        )

    return {
        "sleeves": rows,
        "total": total,
        "metrics": metrics,
        "days": len(returns),
    }
