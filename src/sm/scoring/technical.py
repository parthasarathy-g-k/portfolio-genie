"""Technical score 0-100 from indicator state.

Absolute rubric, not cross-sectional: technical conditions are comparable
across instruments. Weights favour trend and momentum because those have the
most durable evidence; volatility is a small penalty, not a signal.
"""

from __future__ import annotations

import datetime as dt

from ..db import init_db
from ..features import technical

WEIGHTS = {
    "trend": 0.30,
    "momentum": 0.25,
    "relative_strength": 0.20,
    "volume": 0.10,
    "structure": 0.10,
    "volatility": 0.05,
}


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None


def _momentum_score(value: float | None) -> float | None:
    if value is None:
        return None
    return _clip((value * 100.0 + 10.0) / 40.0 * 100.0)


CONTRAINED = ("trend", "momentum", "relative_strength", "structure", "volatility")


def score(features: dict, variant: str = "trend") -> dict:
    close = features["close"]

    trend_parts = [
        100.0 if features["sma50"] and close > features["sma50"] else 0.0,
        100.0 if features["sma200"] and close > features["sma200"] else 0.0,
        100.0
        if features["sma50"] and features["sma200"] and features["sma50"] > features["sma200"]
        else 0.0,
    ]
    if features["sma200_slope_1m"] is not None:
        trend_parts.append(_clip((features["sma200_slope_1m"] + 3.0) / 6.0 * 100.0))
    trend = _mean(trend_parts)

    momentum = _mean(
        [
            _momentum_score(features["ret_3m"]),
            _momentum_score(features["ret_6m"]),
            _momentum_score(features["ret_12_1"]),
        ]
    )
    relative = (
        _clip((features["relative_6m"] * 100.0 + 10.0) / 30.0 * 100.0)
        if features["relative_6m"] is not None
        else None
    )
    volume = (
        _clip((features["volume_ratio"] - 0.7) / 0.9 * 100.0)
        if features["volume_ratio"] is not None
        else None
    )
    structure = (
        100.0 * (close - features["low_52w"]) / (features["high_52w"] - features["low_52w"])
        if features["high_52w"] > features["low_52w"]
        else None
    )
    volatility = (
        _clip((12.0 - features["atr_pct"]) / 10.0 * 100.0)
        if features["atr_pct"] is not None
        else None
    )

    parts = {
        "trend": trend,
        "momentum": momentum,
        "relative_strength": relative,
        "volume": volume,
        "structure": structure,
        "volatility": volatility,
    }
    if variant == "contrarian":
        # The factor decomposition showed trend/momentum/RS/structure/volatility
        # with negative IC in this universe. Test the inverse honestly rather
        # than assuming it; volume stays directional because it was positive.
        for key in CONTRAINED:
            if parts[key] is not None:
                parts[key] = 100.0 - parts[key]

    available = {k: w for k, w in WEIGHTS.items() if parts[k] is not None}
    total_weight = sum(available.values())
    composite = (
        sum(parts[k] * w for k, w in available.items()) / total_weight if total_weight else None
    )

    return {
        **features,
        **{k: (round(v, 1) if v is not None else None) for k, v in parts.items()},
        "composite": round(composite, 1) if composite is not None else None,
        "variant": variant,
        "above_50dma": bool(features["sma50"] and close > features["sma50"]),
        "above_200dma": bool(features["sma200"] and close > features["sma200"]),
    }


def run(
    symbol: str,
    benchmark_symbol: str | None = None,
    market: str = "IN",
) -> dict | None:
    market = market.upper()
    if benchmark_symbol is None:
        benchmark_symbol = "^NSEI" if market == "IN" else "^GSPC"

    df = technical.load_history(symbol)
    if df is None or len(df) < 60:
        flag = f" --market {market}" if market != "IN" else ""
        raise ValueError(
            f"{symbol}: not enough price history — run `sm ingest prices --symbol {symbol}{flag}`"
        )
    benchmark = technical.load_history(benchmark_symbol) if benchmark_symbol else None
    result = score(technical.compute(df, benchmark))

    isin = f"NSE:{symbol.upper()}" if market == "IN" else f"US:{symbol.upper()}"
    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO technical_scores
                (isin, symbol, as_of, composite, trend, momentum, relative_strength,
                 volume, structure, volatility, rsi, atr_pct, ret_3m, ret_6m, ret_12m,
                 above_50dma, above_200dma)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                isin,
                symbol.upper(),
                result["as_of"] or dt.date.today(),
                result["composite"],
                result["trend"],
                result["momentum"],
                result["relative_strength"],
                result["volume"],
                result["structure"],
                result["volatility"],
                result["rsi"],
                result["atr_pct"],
                result["ret_3m"],
                result["ret_6m"],
                result["ret_12m"],
                result["above_50dma"],
                result["above_200dma"],
            ],
        )
    finally:
        con.close()
    return result
