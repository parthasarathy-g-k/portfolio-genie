"""Fund quality: rolling returns, risk, and downside capture vs Nifty 50."""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from ..connectors.amfi import is_domestic_equity
from ..db import init_db, query
from .technical import load_history

RISK_FREE = 0.065


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def _score_fund(series: pd.Series, benchmark: pd.Series) -> dict | None:
    # A zero NAV (bad feed row) makes pct_change infinite and destroys
    # drawdown/vol. Treat it as missing rather than as a -100% return.
    series = series.replace(0, float("nan")).dropna()
    if len(series) < 260:
        return None
    returns = series.pct_change().replace([float("inf"), float("-inf")], float("nan")).dropna()
    if len(returns) < 250:
        return None
    vol = float(returns.std() * math.sqrt(252))
    if not math.isfinite(vol):
        return None

    def cagr(days: int) -> float | None:
        if len(series) <= days:
            return None
        start = float(series.iloc[-1 - days])
        years = days / 252
        return (float(series.iloc[-1]) / start) ** (1 / years) - 1 if start > 0 else None

    ret1 = cagr(252)
    ret3 = cagr(756)

    curve = series / series.cummax()
    max_dd = float((curve - 1).min())

    base = ret3 if ret3 is not None else ret1
    # Near-zero volatility makes Sharpe meaningless (liquid funds).
    sharpe = ((base - RISK_FREE) / vol) if base is not None and vol >= 0.02 else None

    aligned = pd.concat(
        [returns.rename("fund"), benchmark.pct_change().rename("bench")],
        axis=1,
        join="inner",
    ).dropna()
    downside = aligned[aligned["bench"] < 0]
    dc = None
    if not downside.empty and downside["bench"].mean() != 0:
        dc = 100.0 * float(downside["fund"].mean() / downside["bench"].mean())

    return_score = _clip(((base or 0) * 100 + 5) / 30 * 100)
    sharpe_score = _clip(((sharpe or 0) + 0.5) / 2.5 * 100)
    dd_score = _clip((40 + max_dd * 100) / 40 * 100)
    dc_score = _clip((120 - (dc if dc is not None else 90)) / 80 * 100)

    score = 0.40 * return_score + 0.25 * sharpe_score + 0.20 * dd_score + 0.15 * dc_score
    return {
        "cagr_1y": ret1,
        "cagr_3y": ret3,
        "vol": vol,
        "max_dd": max_dd,
        "sharpe": sharpe,
        "downside_capture": dc,
        "score": round(score, 1),
    }


def run() -> list[dict]:
    """Score every scheme that has enough NAV history, not just holdings."""
    frame = query(
        """
        SELECT scheme_code, any_value(scheme_name) AS scheme_name
        FROM mf_nav
        GROUP BY scheme_code
        HAVING count(*) >= 300
        """
    )
    if frame.is_empty():
        raise ValueError("no NAV history — run `sm ingest mf-history`")
    positions = [row for row in frame.to_dicts() if is_domestic_equity(row.get("scheme_name"))]
    if not positions:
        raise ValueError("no domestic equity NAV history — run `sm ingest mf-history`")

    codes = [row["scheme_code"] for row in positions]
    placeholders = ",".join("?" for _ in codes)
    frame = query(
        f"SELECT scheme_code, nav_date, nav FROM mf_nav WHERE scheme_code IN ({placeholders})",
        codes,
    )
    if frame.is_empty():
        raise ValueError("no NAV history — run `sm ingest mf-history`")

    df = frame.to_pandas()
    df["nav_date"] = pd.to_datetime(df["nav_date"])
    pivot = df.pivot_table(
        index="nav_date", columns="scheme_code", values="nav", aggfunc="last"
    ).sort_index()

    benchmark = load_history("^NSEI")
    if benchmark is None:
        raise ValueError("Nifty history missing")
    bench_close = benchmark["close"].astype(float)

    names = {row["scheme_code"]: row["scheme_name"] for row in positions}
    results = []
    for code in codes:
        if code not in pivot.columns:
            continue
        metrics = _score_fund(pivot[code], bench_close)
        if metrics is None:
            continue
        results.append({"scheme_code": code, "scheme_name": names.get(code, code), **metrics})

    today = dt.date.today()
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO fund_scores
                (scheme_code, as_of, cagr_1y, cagr_3y, vol, max_dd, sharpe,
                 downside_capture, score)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            [
                [
                    row["scheme_code"],
                    today,
                    row["cagr_1y"],
                    row["cagr_3y"],
                    row["vol"],
                    row["max_dd"],
                    row["sharpe"],
                    row["downside_capture"],
                    row["score"],
                ]
                for row in results
            ],
        )
    finally:
        con.close()

    return sorted(results, key=lambda row: row["score"], reverse=True)
