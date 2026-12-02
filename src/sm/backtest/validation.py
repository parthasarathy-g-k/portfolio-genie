"""Walk-forward validation of the technical score.

At each month end, score every constituent using only data available up to that
date, then compare with the next 21/63 trading days. No look-ahead: the scoring
slice ends at `t`; the future is used only to evaluate.

A short sample can show that a score is broken. It cannot prove an edge.
"""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from ..db import init_db, query
from ..features import technical
from ..scoring import technical as technical_score


def _load_universe() -> dict[str, pd.DataFrame]:
    frame = query(
        """
        SELECT symbol, trade_date, open, high, low, close, volume
        FROM prices_history
        WHERE isin LIKE 'NSE:%'
        ORDER BY symbol, trade_date
        """
    )
    if frame.is_empty():
        return {}
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    universe = {}
    for symbol, group in df.groupby("symbol"):
        series = group.set_index("trade_date").sort_index()
        if len(series) >= 200:
            universe[str(symbol)] = series
    return universe


def _month_ends(index: pd.DatetimeIndex) -> list[pd.Timestamp]:
    if len(index) == 0:
        return []
    frame = pd.Series(index, index=index)
    grouped = frame.groupby([index.year, index.month]).max()
    return sorted(grouped.tolist())


def _forward_return(frame: pd.DataFrame, when: pd.Timestamp, horizon: int) -> float | None:
    position = frame.index.get_indexer([when])[0]
    if position < 0 or position + horizon >= len(frame):
        return None
    start = frame["close"].iloc[position]
    end = frame["close"].iloc[position + horizon]
    if not start or start <= 0:
        return None
    return float(end / start - 1.0)


FACTORS = (
    "composite",
    "trend",
    "momentum",
    "relative_strength",
    "volume",
    "structure",
    "volatility",
)


def ic(group: pd.DataFrame, column: str = "score") -> float | None:
    """Spearman = Pearson on ranks. Avoids a scipy dependency."""
    subset = group[[column, "fwd"]].dropna()
    if len(subset) < 5:
        return None
    value = subset[column].rank().corr(subset["fwd"].rank())
    return None if pd.isna(value) else float(value)


def quintile_spread(group: pd.DataFrame, column: str = "score") -> float | None:
    subset = group[[column, "fwd"]].dropna()
    if len(subset) < 5:
        return None
    ordered = subset.sort_values(column)
    size = max(1, int(len(ordered) * 0.2))
    return float(ordered.tail(size)["fwd"].mean() - ordered.head(size)["fwd"].mean())


def _stats(ics: list[float], spreads: list[float]) -> dict:
    mean_ic = sum(ics) / len(ics) if ics else None
    std_ic = (
        math.sqrt(sum((x - mean_ic) ** 2 for x in ics) / max(len(ics) - 1, 1))
        if ics and mean_ic is not None and len(ics) > 1
        else None
    )
    t_stat = (mean_ic / (std_ic / math.sqrt(len(ics)))) if mean_ic and std_ic else None
    return {
        "mean_ic": mean_ic,
        "t_stat": t_stat,
        "ic_positive": (sum(1 for x in ics if x > 0) / len(ics)) if ics else None,
        "mean_spread": (sum(spreads) / len(spreads)) if spreads else None,
        "spread_positive": (sum(1 for x in spreads if x > 0) / len(spreads)) if spreads else None,
        "dates": len(ics),
    }


def run(horizon: int = 21, variant: str = "trend") -> dict:
    universe = _load_universe()
    if len(universe) < 5:
        raise ValueError("need at least 5 symbols with 200+ days of history")

    nifty = technical.load_history("^NSEI")
    if nifty is None:
        raise ValueError("Nifty history missing — run `sm ingest regime`")

    dates = _month_ends(nifty.index)
    records = []
    for when in dates:
        for symbol, frame in universe.items():
            if frame.index[0] > when:
                continue
            slice_ = frame.loc[:when]
            if len(slice_) < 200:
                continue
            features = technical.compute(slice_, nifty.loc[:when])
            scored = technical_score.score(features, variant=variant)
            if scored["composite"] is None:
                continue
            forward = _forward_return(frame, when, horizon)
            if forward is None:
                continue
            record = {"date": when, "symbol": symbol, "fwd": forward}
            for factor in FACTORS:
                record[factor] = scored.get(factor)
            records.append(record)

    if not records:
        raise ValueError("no observations — check history depth")

    data = pd.DataFrame(records)
    factor_results: dict[str, dict] = {}
    for factor in FACTORS:
        ics, spreads = [], []
        for _, group in data.groupby("date"):
            value = ic(group, factor)
            if value is not None:
                ics.append(value)
            spread = quintile_spread(group, factor)
            if spread is not None:
                spreads.append(spread)
        factor_results[factor] = _stats(ics, spreads)

    composite = factor_results["composite"]
    verdict = "inconclusive"
    if composite["mean_ic"] is not None and composite["t_stat"] is not None:
        if composite["mean_ic"] > 0.03 and composite["t_stat"] > 2:
            verdict = "suggestive (needs a longer sample)"
        elif composite["mean_ic"] <= 0:
            verdict = "no edge in this sample"

    result = {
        "horizon": horizon,
        "observations": len(data),
        "symbols": len(universe),
        "dates": composite["dates"],
        "mean_ic": composite["mean_ic"],
        "ic_positive": composite["ic_positive"],
        "t_stat": composite["t_stat"],
        "mean_spread": composite["mean_spread"],
        "spread_positive": composite["spread_positive"],
        "verdict": verdict,
        "variant": variant,
        "factors": factor_results,
    }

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
                f"technical_{variant}",
                horizon,
                result["observations"],
                result["dates"],
                result["mean_ic"],
                result["ic_positive"],
                result["t_stat"],
                result["mean_spread"],
                result["spread_positive"],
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
                    f"technical_{variant}",
                    horizon,
                    factor,
                    result["observations"],
                    stats["mean_ic"],
                    stats["ic_positive"],
                    stats["t_stat"],
                    stats["mean_spread"],
                ]
                for factor, stats in factor_results.items()
            ],
        )
    finally:
        con.close()

    return result
