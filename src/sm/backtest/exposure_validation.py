"""Event study: do macro-context stances precede the expected return?

For every macro row that names a ticker, expand the ticker list, take the next
tradable close on or after the event date, and measure the forward return. Then
compare `india_tailwind`/`supportive` rows with `india_headwind`/`restrictive`
rows. No look-ahead: the stance is known on the event date; the return is future.

This is a small, overlapping sample. It can show the map is broken. It cannot
prove an edge.
"""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from ..db import init_db, query
from ..features.exposure import stance_weight


def _prices() -> dict[str, pd.Series]:
    frame = query(
        """
        SELECT symbol, trade_date, close FROM prices_history
        WHERE isin LIKE 'NSE:%'
        ORDER BY symbol, trade_date
        """
    )
    if frame.is_empty():
        return {}
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    out = {}
    for symbol, group in df.groupby("symbol"):
        series = group.set_index("trade_date")["close"].astype(float).sort_index()
        if len(series) >= 60:
            out[str(symbol)] = series
    return out


def _forward(series: pd.Series, when: dt.date, horizon: int) -> float | None:
    """Enter at the first close strictly after the event date.

    Same-day close would look ahead for events announced after the bell, so the
    study is deliberately conservative.
    """
    position = series.index.searchsorted(pd.Timestamp(when), side="right")
    if position >= len(series) or position + horizon >= len(series):
        return None
    start = series.iloc[position]
    end = series.iloc[position + horizon]
    if not start or start <= 0:
        return None
    return float(end / start - 1.0)


def _welch(left: pd.Series, right: pd.Series) -> float | None:
    if len(left) < 2 or len(right) < 2:
        return None
    denominator = math.sqrt(left.var(ddof=1) / len(left) + right.var(ddof=1) / len(right))
    if not denominator:
        return None
    return float((left.mean() - right.mean()) / denominator)


def _summary(data: pd.DataFrame) -> dict:
    tail = data[data["sign"] > 0]
    head = data[data["sign"] < 0]
    classified = data[data["sign"] != 0]
    hit = ((classified["sign"] > 0) & (classified["fwd"] > 0)) | (
        (classified["sign"] < 0) & (classified["fwd"] < 0)
    )
    return {
        "tailwind_n": len(tail),
        "headwind_n": len(head),
        "tailwind_mean": float(tail["fwd"].mean()) if len(tail) else None,
        "headwind_mean": float(head["fwd"].mean()) if len(head) else None,
        "spread": (
            float(tail["fwd"].mean() - head["fwd"].mean()) if len(tail) and len(head) else None
        ),
        "hit_rate": float(hit.mean()) if len(classified) else None,
        "t_stat": _welch(tail["fwd"], head["fwd"]),
    }


def _verdict(result: dict, dates: int) -> str:
    classified = result["tailwind_n"] + result["headwind_n"]
    if classified < 20 or dates < 8:
        return "insufficient sample"
    if result["spread"] is not None and result["spread"] > 0:
        if result["t_stat"] is not None and result["t_stat"] > 2:
            return "suggestive (small sample)"
        return "inconclusive"
    return "no edge in this sample"


def run(horizon: int = 21) -> dict:
    frame = query(
        """
        SELECT symbol, theme, dimension, event_date, stance, note, source_url
        FROM macro_events
        WHERE coalesce(symbol, '') <> ''
        ORDER BY event_date
        """
    )
    if frame.is_empty():
        raise ValueError("no symbol-linked macro rows — import macro context first")

    prices = _prices()
    if len(prices) < 5:
        raise ValueError("need at least 5 symbols with price history")

    today = dt.date.today()
    records = []
    for row in frame.to_dicts():
        event_date = row["event_date"]
        if isinstance(event_date, dt.datetime):
            event_date = event_date.date()
        if event_date is None or event_date > today:
            continue
        sign = stance_weight(row["stance"])
        if sign == 0:
            continue
        symbols = {
            part.strip().upper()
            for part in str(row["symbol"]).replace(",", ";").split(";")
            if part.strip()
        }
        for symbol in symbols:
            series = prices.get(symbol)
            if series is None:
                continue
            forward = _forward(series, event_date, horizon)
            if forward is None:
                continue
            records.append(
                {
                    "date": event_date,
                    "symbol": symbol,
                    "theme": row["theme"],
                    "dimension": row["dimension"],
                    "sign": sign,
                    "fwd": forward,
                }
            )

    if not records:
        raise ValueError("no forward returns — check price history or event dates")

    data = pd.DataFrame(records)
    overall = _summary(data)
    result = {
        "horizon": horizon,
        "observations": len(data),
        "symbols": int(data["symbol"].nunique()),
        "dates": int(data["date"].nunique()),
        **overall,
        "verdict": _verdict(overall, int(data["date"].nunique())),
        "by_dimension": {},
    }

    for dimension, group in data.groupby("dimension"):
        if len(group) < 3:
            continue
        stats = _summary(group)
        stats["observations"] = len(group)
        stats["verdict"] = _verdict(stats, int(group["date"].nunique()))
        result["by_dimension"][str(dimension)] = stats

    con = init_db()
    try:
        con.execute(
            """
            INSERT INTO validation_runs
                (run_at, model, horizon, observations, dates, mean_ic,
                 ic_positive, t_stat, mean_spread, spread_positive, verdict)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                dt.datetime.now(),
                "macro_event",
                horizon,
                result["observations"],
                result["dates"],
                None,
                None,
                result["t_stat"],
                result["spread"],
                result["hit_rate"],
                result["verdict"],
            ],
        )
        con.executemany(
            """
            INSERT INTO validation_factors
                (run_at, model, horizon, factor, observations, mean_ic, ic_positive,
                 t_stat, mean_spread)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            [
                [
                    dt.datetime.now(),
                    "macro_event",
                    horizon,
                    dimension,
                    stats["observations"],
                    None,
                    stats["hit_rate"],
                    stats["t_stat"],
                    stats["spread"],
                ]
                for dimension, stats in result["by_dimension"].items()
            ],
        )
    finally:
        con.close()

    return result
