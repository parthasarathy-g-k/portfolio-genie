"""Technical indicators from adjusted daily history.

Indicators describe state, not destiny. They are used to time entries/exits and
to detect when price disagrees with the fundamental view.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..db import query


def load_history(symbol: str) -> pd.DataFrame | None:
    frame = query(
        """
        SELECT trade_date, open, high, low, close, volume
        FROM prices_history
        WHERE upper(symbol) = ?
        ORDER BY trade_date
        """,
        [symbol.upper()],
    )
    if frame.is_empty():
        return None
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    return df.set_index("trade_date").sort_index()


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    roll_up = up.ewm(alpha=1 / period, adjust=False).mean()
    roll_down = down.ewm(alpha=1 / period, adjust=False).mean()
    rs = roll_up / roll_down.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    true_range = pd.concat(
        [high - low, (high - close.shift()).abs(), (low - close.shift()).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()


def _return(close: pd.Series, days: int) -> float | None:
    if len(close) <= days:
        return None
    past = close.iloc[-1 - days]
    if not past or past <= 0:
        return None
    return float(close.iloc[-1] / past - 1.0)


def compute(df: pd.DataFrame, benchmark: pd.DataFrame | None = None) -> dict:
    close = df["close"].astype(float)
    last = float(close.iloc[-1])

    sma50_series = close.rolling(50).mean()
    sma200_series = close.rolling(200).mean()
    sma50 = float(sma50_series.iloc[-1]) if not np.isnan(sma50_series.iloc[-1]) else None
    sma200 = float(sma200_series.iloc[-1]) if not np.isnan(sma200_series.iloc[-1]) else None

    slope_1m = None
    if len(sma200_series) > 21 and not np.isnan(sma200_series.iloc[-22]):
        base = float(sma200_series.iloc[-22])
        if base > 0:
            slope_1m = 100.0 * (sma200 / base - 1.0) if sma200 else None

    rsi_series = _rsi(close)
    atr_series = _atr(df)
    rsi = float(rsi_series.iloc[-1]) if not np.isnan(rsi_series.iloc[-1]) else None
    atr_pct = (
        100.0 * float(atr_series.iloc[-1]) / last if not np.isnan(atr_series.iloc[-1]) else None
    )

    window = close.tail(252)
    high_52 = float(window.max())
    low_52 = float(window.min())

    volume = df["volume"].astype(float)
    vol_20 = float(volume.tail(20).mean()) if len(volume) >= 20 else None
    vol_60 = float(volume.iloc[-80:-20].mean()) if len(volume) >= 80 else None
    vol_ratio = (vol_20 / vol_60) if vol_20 and vol_60 else None

    ret_3m = _return(close, 63)
    ret_6m = _return(close, 126)
    ret_12m = _return(close, 252)
    ret_12_1 = float(close.iloc[-21] / close.iloc[-252] - 1.0) if len(close) > 252 else None

    relative = None
    if benchmark is not None and not benchmark.empty:
        bench_close = benchmark["close"].astype(float)
        bench_6m = _return(bench_close, 126)
        if bench_6m is not None and ret_6m is not None:
            relative = ret_6m - bench_6m

    return {
        "as_of": df.index[-1].date(),
        "close": last,
        "sma50": sma50,
        "sma200": sma200,
        "sma200_slope_1m": slope_1m,
        "rsi": rsi,
        "atr_pct": atr_pct,
        "high_52w": high_52,
        "low_52w": low_52,
        "volume_ratio": vol_ratio,
        "ret_3m": ret_3m,
        "ret_6m": ret_6m,
        "ret_12m": ret_12m,
        "ret_12_1": ret_12_1,
        "relative_6m": relative,
    }
