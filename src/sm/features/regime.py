"""Market regime: trend, breadth, volatility, drawdown.

Regime does not pick stocks. It decides how much risk to deploy and how fast.
"""

from __future__ import annotations

import pandas as pd

from ..db import init_db, query
from .technical import load_history


def score_regime(
    close: float,
    sma50: float | None,
    sma200: float | None,
    breadth: float | None,
    vix_percentile: float | None,
    drawdown: float | None,
) -> dict:
    """Pure scoring function, testable without a database."""
    trend = 0.0
    if sma200 and close > sma200:
        trend += 40.0
    if sma50 and sma200 and sma50 > sma200:
        trend += 30.0
    if sma50 and close > sma50:
        trend += 30.0

    breadth_score = breadth
    vix_score = 100.0 - vix_percentile if vix_percentile is not None else None
    drawdown_score = (
        max(0.0, min(100.0, 100.0 + drawdown * 100.0 * 2.0)) if drawdown is not None else None
    )

    parts = [
        (trend, 0.40),
        (breadth_score, 0.25),
        (vix_score, 0.20),
        (drawdown_score, 0.15),
    ]
    available = [(value, weight) for value, weight in parts if value is not None]
    total_weight = sum(weight for _, weight in available)
    composite = (
        sum(value * weight for value, weight in available) / total_weight if total_weight else None
    )

    state = (
        "risk_on"
        if composite is not None and composite >= 65
        else "neutral"
        if composite is not None and composite >= 45
        else "risk_off"
        if composite is not None and composite >= 25
        else "crisis"
        if composite is not None
        else "unknown"
    )

    return {
        "score": round(composite, 1) if composite is not None else None,
        "state": state,
        "trend": round(trend, 1),
        "breadth_score": round(breadth_score, 1) if breadth_score is not None else None,
        "vix_score": round(vix_score, 1) if vix_score is not None else None,
        "drawdown_score": round(drawdown_score, 1) if drawdown_score is not None else None,
    }


def _breadth() -> tuple[float | None, int]:
    # Only index constituents count. Held ETFs in prices_history would
    # otherwise distort the breadth measure.
    frame = query(
        """
        SELECT p.isin, p.close
        FROM prices_history p
        JOIN index_constituents c
          ON upper(p.symbol) = c.symbol AND c.index_name = 'NIFTY 50'
        WHERE p.isin LIKE 'NSE:%'
        ORDER BY p.isin, p.trade_date
        """
    )
    # No constituent list means no breadth reading. Falling back to every NSE
    # series would mix held ETFs into the measure, so breadth stays missing and
    # score_regime re-weights the remaining inputs.
    if frame.is_empty():
        return None, 0
    df = frame.to_pandas()
    above = 0
    total = 0
    for _, group in df.groupby("isin"):
        closes = group["close"].astype(float)
        if len(closes) < 200:
            continue
        total += 1
        if closes.iloc[-1] > closes.tail(200).mean():
            above += 1
    if total < 5:
        return None, total
    return 100.0 * above / total, total


def compute() -> dict:
    nifty = load_history("^NSEI")
    if nifty is None or len(nifty) < 200:
        raise ValueError("Nifty history missing — run `sm ingest regime`")

    close_series = nifty["close"].astype(float)
    close = float(close_series.iloc[-1])
    sma50 = float(close_series.rolling(50).mean().iloc[-1])
    sma200 = float(close_series.rolling(200).mean().iloc[-1])
    window = close_series.tail(252)
    drawdown = float(close / window.max() - 1.0)

    vix = load_history("^INDIAVIX")
    vix_last = vix_percentile = None
    if vix is not None and len(vix) >= 60:
        vix_series = vix["close"].astype(float)
        vix_last = float(vix_series.iloc[-1])
        vix_percentile = 100.0 * float((vix_series.tail(252) <= vix_last).mean())

    breadth, breadth_n = _breadth()
    scored = score_regime(close, sma50, sma200, breadth, vix_percentile, drawdown)

    return {
        "as_of": nifty.index[-1].date(),
        "nifty_close": close,
        "sma50": sma50,
        "sma200": sma200,
        "drawdown_52w": drawdown,
        "vix": vix_last,
        "vix_percentile": vix_percentile,
        "breadth": breadth,
        "breadth_n": breadth_n,
        **scored,
    }


def run() -> dict:
    result = compute()
    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO regime_daily
                (trade_date, nifty_close, sma50, sma200, drawdown_52w, vix,
                 vix_percentile, breadth, score, state)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            [
                result["as_of"],
                result["nifty_close"],
                result["sma50"],
                result["sma200"],
                result["drawdown_52w"],
                result["vix"],
                result["vix_percentile"],
                result["breadth"],
                result["score"],
                result["state"],
            ],
        )
    finally:
        con.close()
    return result


def latest(limit: int = 10):
    return query("SELECT * FROM regime_daily ORDER BY trade_date DESC LIMIT ?", [limit])


def backfill() -> int:
    """Recompute the daily regime across the stored Nifty history."""
    nifty = load_history("^NSEI")
    if nifty is None or len(nifty) < 200:
        raise ValueError("Nifty history missing")

    vix = load_history("^INDIAVIX")
    close = nifty["close"].astype(float)
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()
    drawdown = close / close.rolling(252, min_periods=60).max() - 1.0

    vix_pct = None
    if vix is not None and len(vix) >= 60:
        vix_close = vix["close"].astype(float)
        vix_pct = vix_close.rolling(252, min_periods=60).apply(
            lambda window: 100.0 * (window <= window[-1]).mean(), raw=True
        )

    members = query(
        "SELECT symbol FROM index_constituents WHERE index_name = 'NIFTY 50'"
    ).to_dicts()
    symbols = {row["symbol"].upper() for row in members}
    breadth = None
    if symbols:
        frame = query(
            "SELECT symbol, trade_date, close FROM prices_history WHERE isin LIKE 'NSE:%'"
        )
        if not frame.is_empty():
            df = frame.to_pandas()
            df = df[df["symbol"].isin(symbols)]
            df["trade_date"] = pd.to_datetime(df["trade_date"])
            pivot = df.pivot_table(
                index="trade_date", columns="symbol", values="close", aggfunc="last"
            ).sort_index()
            means = pivot.rolling(200, min_periods=120).mean()
            valid = pivot.notna() & means.notna()
            above = (pivot > means) & valid
            breadth = 100.0 * above.sum(axis=1) / valid.sum(axis=1).replace(0, float("nan"))

    rows = []
    for day in close.index:
        value = float(close.loc[day])
        s50 = float(sma50.loc[day]) if pd.notna(sma50.loc[day]) else None
        s200 = float(sma200.loc[day]) if pd.notna(sma200.loc[day]) else None
        dd = float(drawdown.loc[day]) if pd.notna(drawdown.loc[day]) else None
        vx = (
            float(vix.loc[vix.index <= day, "close"].iloc[-1])
            if vix is not None and (vix.index <= day).any()
            else None
        )
        vp = (
            float(vix_pct.loc[day])
            if vix_pct is not None and day in vix_pct.index and pd.notna(vix_pct.loc[day])
            else None
        )
        bd = (
            float(breadth.loc[day])
            if breadth is not None and day in breadth.index and pd.notna(breadth.loc[day])
            else None
        )
        if s200 is None:
            continue
        scored = score_regime(value, s50, s200, bd, vp, dd)
        rows.append(
            [
                day.date(),
                value,
                s50,
                s200,
                dd,
                vx,
                vp,
                bd,
                scored["score"],
                scored["state"],
            ]
        )

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO regime_daily
                (trade_date, nifty_close, sma50, sma200, drawdown_52w, vix,
                 vix_percentile, breadth, score, state)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()
    return len(rows)
