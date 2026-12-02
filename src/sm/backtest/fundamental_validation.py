"""Point-in-time validation of the fundamental quality score.

At each quarter end, use only filings with `known_at <= t`, rank the universe,
and compare with forward returns. No look-ahead: `known_at` is the filing date.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..db import init_db, query
from ..scoring.fundamental import WEIGHTS, _avg, _metrics, _percentile
from .validation import _stats, ic, quintile_spread

FACTORS = (
    "composite",
    "profitability",
    "growth",
    "balance_sheet",
    "cash_quality",
    "valuation",
)

WEIGHT_SETS = {
    "quality": WEIGHTS,
    # Chosen from the factor decomposition: keep what had positive IC, drop
    # balance sheet entirely, shrink profitability.
    "value_cash": {
        "valuation": 0.45,
        "cash_quality": 0.30,
        "growth": 0.15,
        "profitability": 0.10,
        "balance_sheet": 0.0,
    },
}

METRICS = (
    "roe",
    "roa",
    "net_margin",
    "op_margin",
    "debt_to_equity",
    "cfo_to_ni",
    "fcf_margin",
    "pe",
    "pb",
    "revenue_cagr",
    "eps_cagr",
    "revenue_growth",
)


def _quarter_ends(index: pd.DatetimeIndex) -> list[pd.Timestamp]:
    if len(index) == 0:
        return []
    frame = pd.Series(index, index=index)
    grouped = frame.groupby([index.year, index.quarter]).max()
    return sorted(grouped.tolist())


def _load_fundamentals() -> dict[str, list[dict]]:
    frame = query(
        """
        SELECT * FROM fundamentals
        WHERE fiscal_period = 'FY' AND known_at IS NOT NULL AND symbol IS NOT NULL
        ORDER BY period_end
        """
    )
    if frame.is_empty():
        return {}
    grouped: dict[str, list[dict]] = {}
    for row in frame.to_dicts():
        grouped.setdefault(row["isin"], []).append(row)
    return grouped


def _load_prices() -> dict[str, pd.Series]:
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
    prices = {}
    for symbol, group in df.groupby("symbol"):
        prices[str(symbol)] = group.set_index("trade_date")["close"].astype(float)
    return prices


def _score_snapshot(snapshot: list[dict], weights: dict) -> None:
    def column(name: str) -> list[float]:
        return [item["metrics"][name] for item in snapshot if item["metrics"].get(name) is not None]

    cols = {name: column(name) for name in METRICS}

    def rank(name: str, value: float | None, invert: bool = False) -> float | None:
        return _percentile(cols[name], value, invert)

    for item in snapshot:
        m = item["metrics"]
        profitability = _avg(
            rank("roe", m["roe"]),
            rank("roa", m["roa"]),
            rank("net_margin", m["net_margin"]),
            rank("op_margin", m["op_margin"]),
        )
        growth = _avg(
            rank("revenue_cagr", m["revenue_cagr"]),
            rank("eps_cagr", m["eps_cagr"]),
            rank("revenue_growth", m["revenue_growth"]),
        )
        balance = rank("debt_to_equity", m["debt_to_equity"], invert=True)
        cash = _avg(
            rank("cfo_to_ni", min(m["cfo_to_ni"], 2.0) if m["cfo_to_ni"] else None),
            rank("fcf_margin", m["fcf_margin"]),
        )
        valuation = _avg(rank("pe", m["pe"], invert=True), rank("pb", m["pb"], invert=True))

        parts = {
            "profitability": profitability,
            "growth": growth,
            "balance_sheet": balance,
            "cash_quality": cash,
            "valuation": valuation,
        }
        available = {k: w for k, w in weights.items() if parts[k] is not None and w > 0}
        total = sum(available.values())
        item["parts"] = parts
        item["score"] = sum(parts[k] * w for k, w in available.items()) / total if total else None


def run(horizon: int = 63, variant: str = "quality") -> dict:
    weights = WEIGHT_SETS.get(variant)
    if weights is None:
        raise ValueError(f"unknown variant {variant!r}; known: {sorted(WEIGHT_SETS)}")

    fundamentals = _load_fundamentals()
    prices = _load_prices()
    if len(fundamentals) < 5 or len(prices) < 5:
        raise ValueError("need at least 5 symbols with fundamentals and prices")

    nifty = query(
        "SELECT trade_date FROM prices_history WHERE symbol = '^NSEI' ORDER BY trade_date"
    ).to_pandas()
    if nifty.empty:
        raise ValueError("Nifty history missing — run `sm ingest regime`")
    dates = _quarter_ends(pd.DatetimeIndex(nifty["trade_date"]))

    records = []
    for when in dates:
        snapshot = []
        for isin, history in fundamentals.items():
            known = [
                row
                for row in history
                if row["known_at"] is not None and row["known_at"] <= when.date()
            ]
            if not known:
                continue
            latest = max(known, key=lambda row: row["period_end"])
            symbol = latest.get("symbol")
            if not symbol:
                continue
            series = prices.get(symbol.upper())
            if series is None:
                continue
            upto = series.loc[:when]
            if upto.empty:
                continue
            price = float(upto.iloc[-1])
            metrics = _metrics(latest, known, price, as_of=when.date())
            snapshot.append({"isin": isin, "symbol": symbol, "metrics": metrics})

        if len(snapshot) < 6:
            continue
        _score_snapshot(snapshot, weights)

        for item in snapshot:
            if item.get("score") is None:
                continue
            symbol = item["symbol"].upper()
            series = prices.get(symbol)
            if series is None:
                continue
            position = series.index.get_indexer([when], method="pad")[0]
            if position < 0 or position + horizon >= len(series):
                continue
            start = series.iloc[position]
            end = series.iloc[position + horizon]
            if not start or start <= 0:
                continue
            record = {
                "date": when,
                "symbol": symbol,
                "composite": item["score"],
                "fwd": float(end / start - 1.0),
            }
            for key, value in item["parts"].items():
                record[key] = value
            records.append(record)

    if not records:
        raise ValueError("no observations — check known_at coverage")

    data = pd.DataFrame(records)

    def _mean_ic(frame: pd.DataFrame) -> float | None:
        values = []
        for _, group in frame.groupby("date"):
            value = ic(group, "composite")
            if value is not None:
                values.append(value)
        return sum(values) / len(values) if values else None

    date_values = sorted(data["date"].unique())
    middle = len(date_values) // 2
    split = {
        "first_half_ic": _mean_ic(data[data["date"].isin(date_values[:middle])]),
        "second_half_ic": _mean_ic(data[data["date"].isin(date_values[middle:])]),
    }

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
        "symbols": len({r["symbol"] for r in records}),
        "observations": len(data),
        "dates": composite["dates"],
        "mean_ic": composite["mean_ic"],
        "ic_positive": composite["ic_positive"],
        "t_stat": composite["t_stat"],
        "mean_spread": composite["mean_spread"],
        "spread_positive": composite["spread_positive"],
        "verdict": verdict,
        "variant": variant,
        "split": split,
        "factors": factor_results,
    }

    con = init_db()
    try:
        con.execute(
            """
            INSERT INTO validation_runs
                (run_at, model, horizon, observations, dates, mean_ic,
                 ic_positive, t_stat, mean_spread, spread_positive, verdict,
                 first_half_ic, second_half_ic)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                dt.datetime.now(),
                f"fundamental_{variant}",
                horizon,
                result["observations"],
                result["dates"],
                result["mean_ic"],
                result["ic_positive"],
                result["t_stat"],
                result["mean_spread"],
                result["spread_positive"],
                result["verdict"],
                split["first_half_ic"],
                split["second_half_ic"],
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
                    f"fundamental_{variant}",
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
