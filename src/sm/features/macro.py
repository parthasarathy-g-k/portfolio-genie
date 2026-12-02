"""Global macro stress and transmission into Indian sectors.

Stress = how unusual the last month's move is in each external price, not a
forecast. Transmission is a stated sensitivity map, not a prediction.
"""

from __future__ import annotations

import pandas as pd

from ..db import query

ABSOLUTE = {"US10Y": True}  # yields move in points, not percent


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def load() -> dict[str, pd.Series]:
    frame = query("SELECT series, trade_date, value FROM macro_daily ORDER BY trade_date")
    if frame.is_empty():
        return {}
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    pivot = df.pivot_table(
        index="trade_date", columns="series", values="value", aggfunc="last"
    ).sort_index()
    return {column: pivot[column].dropna() for column in pivot.columns}


def _change(series: pd.Series, days: int, absolute: bool) -> float | None:
    if len(series) <= days:
        return None
    if absolute:
        return float(series.iloc[-1] - series.iloc[-1 - days])
    previous = series.iloc[-1 - days]
    return float(series.iloc[-1] / previous - 1.0) if previous else None


def _z_change(series: pd.Series, days: int, absolute: bool) -> float | None:
    if len(series) <= days + 30:
        return None
    changes = (series.diff(days) if absolute else series.pct_change(days)).dropna()
    if len(changes) < 30:
        return None
    latest = changes.iloc[-1]
    sd = changes.std()
    if not sd:
        return 0.0
    return float((latest - changes.mean()) / sd)


def stress_score(zscores: list[float]) -> float | None:
    if not zscores:
        return None
    return _clip(50.0 + 12.0 * (sum(zscores) / len(zscores)))


def analyse() -> dict:
    series = load()
    if not series:
        raise ValueError("macro data missing — run `sm ingest macro`")

    out: dict[str, dict] = {}
    zscores: list[float] = []
    for name in ("US10Y", "DXY", "BRENT", "USDINR"):
        values = series.get(name)
        if values is None or len(values) < 30:
            continue
        absolute = ABSOLUTE.get(name, False)
        z = _z_change(values, 21, absolute)
        out[name] = {
            "value": float(values.iloc[-1]),
            "change_1m": _change(values, 21, absolute),
            "change_3m": _change(values, 63, absolute),
            "percentile": 100.0 * float((values.tail(252) <= values.iloc[-1]).mean()),
            "z": z,
        }
        if z is not None:
            zscores.append(z)

    stress = stress_score(zscores)
    label = (
        "calm"
        if stress is not None and stress < 35
        else "normal"
        if stress is not None and stress < 55
        else "elevated"
        if stress is not None and stress < 70
        else "stressed"
        if stress is not None
        else "unknown"
    )

    return {
        "series": out,
        "stress": stress,
        "label": label,
        "as_of": max(values.index[-1] for values in series.values()),
    }


def transmission(result: dict) -> list[dict]:
    series = result.get("series", {})
    notes: list[dict] = []

    inr = series.get("USDINR", {}).get("change_1m")
    crude = series.get("BRENT", {}).get("change_1m")
    us10 = series.get("US10Y", {}).get("change_1m")

    if inr is not None and inr > 0.01:
        notes.append(
            {
                "direction": "tailwind",
                "industries": ["IT - Software", "Pharmaceuticals & Biotechnology"],
                "reason": "INR weaker",
            }
        )
        notes.append(
            {
                "direction": "headwind",
                "industries": ["Oil Gas & Consumable Fuels", "Automobiles"],
                "reason": "import costs",
            }
        )
    if crude is not None and crude > 0.05:
        notes.append(
            {
                "direction": "headwind",
                "industries": [
                    "Automobiles",
                    "Consumer Durables",
                    "Construction Materials",
                ],
                "reason": "crude higher",
            }
        )
    if us10 is not None and us10 > 0.25:
        notes.append(
            {
                "direction": "headwind",
                "industries": ["Financial Services"],
                "reason": "US yields +25bps",
            }
        )
    return notes


def portfolio_beta(weights: dict[str, float], lookback: int = 252) -> dict:
    if not weights:
        return {}
    frame = query(
        """
        SELECT symbol, trade_date, close FROM prices_history
        WHERE isin LIKE 'NSE:%' ORDER BY trade_date
        """
    )
    if frame.is_empty():
        return {}
    df = frame.to_pandas()
    df = df[df["symbol"].isin(weights)]
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    pivot = df.pivot_table(index="trade_date", columns="symbol", values="close", aggfunc="last")
    pivot = pivot.dropna().tail(lookback + 1)
    if pivot.empty:
        return {}
    returns = pivot.pct_change().dropna()
    common = [s for s in weights if s in returns.columns]
    if not common:
        return {}
    portfolio = (returns[common] * pd.Series({s: weights[s] for s in common})).sum(axis=1)

    series = load()
    betas = {}
    for name, values in series.items():
        absolute = ABSOLUTE.get(name, False)
        changes = (values.diff() if absolute else values.pct_change()).dropna()
        aligned = pd.concat([portfolio, changes], axis=1, join="inner").dropna()
        if len(aligned) < 60:
            continue
        covariance = aligned.cov().iloc[0, 1]
        variance = aligned.iloc[:, 1].var()
        betas[name] = float(covariance / variance) if variance else None
    return betas
