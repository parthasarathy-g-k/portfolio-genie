"""Proof of concept: how did the market react around dated events?

Two studies:
  1. Index reaction around RBI MPC and FOMC decisions (event-day, +5d, +20d).
  2. Stock abnormal return around policy events, measured against Nifty.

Entry is the first close strictly after the event date, so an event announced
after the bell is not credited with that day's move.
"""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd

from sm.db import query


def index_series(symbol: str) -> pd.Series:
    frame = query(
        "SELECT trade_date, close FROM prices_history WHERE symbol = ? ORDER BY trade_date",
        [symbol],
    )
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    return df.set_index("trade_date")["close"].astype(float).sort_index()


def forward(series: pd.Series, when: dt.date, horizon: int) -> float | None:
    pos = series.index.searchsorted(pd.Timestamp(when), side="right")
    if pos >= len(series) or pos + horizon >= len(series):
        return None
    start, end = series.iloc[pos], series.iloc[pos + horizon]
    return float(end / start - 1.0) if start > 0 else None


def stats(values: list[float]) -> dict:
    s = pd.Series(values)
    if len(s) < 3:
        return {"n": len(s)}
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s))) if s.std(ddof=1) else None
    return {
        "n": len(s),
        "mean": float(s.mean()),
        "median": float(s.median()),
        "sd": float(s.std(ddof=1)),
        "pos": float((s > 0).mean()),
        "t": t,
    }


def index_study(name: str, series: pd.Series, dates: list[dt.date]) -> None:
    print(f"\n{name}: {len(dates)} events")
    for horizon, label in ((1, "day0"), (5, "+5d"), (20, "+20d")):
        values = [forward(series, d, horizon) for d in dates]
        values = [v for v in values if v is not None]
        if not values:
            continue
        s = stats(values)
        print(
            f"  {label:>5}: n={s['n']:2d} mean={s['mean'] * 100:+.2f}% "
            f"median={s['median'] * 100:+.2f}% pos={s['pos'] * 100:.0f}% "
            f"t={s['t']:+.2f}"
            if s.get("t") is not None
            else f"  {label}: n={s['n']}"
        )


def unconditional(series: pd.Series, horizon: int) -> dict:
    values = []
    for i in range(0, len(series) - horizon - 1, horizon):
        start, end = series.iloc[i], series.iloc[i + horizon]
        if start > 0:
            values.append(float(end / start - 1.0))
    return stats(values)


def main() -> None:
    nifty = index_series("^NSEI")

    for event_type, label in (("mpc_decision", "RBI MPC"), ("fomc_decision", "FOMC")):
        frame = query(
            "SELECT event_date FROM macro_events WHERE event_type = ? ORDER BY event_date",
            [event_type],
        )
        dates = [row["event_date"] for row in frame.to_dicts()]
        dates = [d if isinstance(d, dt.date) else d.date() for d in dates]
        dates = [d for d in dates if d <= dt.date.today()]
        index_study(label, nifty, dates)

    print("\nUnconditional Nifty (for comparison)")
    for horizon in (1, 5, 20):
        s = unconditional(nifty, horizon)
        print(f"  {horizon:2d}d: mean={s['mean'] * 100:+.2f}% pos={s['pos'] * 100:.0f}%")

    # Stock-level: abnormal return around symbol-linked policy events.
    frame = query(
        """
        SELECT upper(symbol) AS symbol, event_date
        FROM policy_events
        WHERE symbol IS NOT NULL AND event_date <= current_date
        """
    )
    events = frame.to_dicts()
    print(f"\nPolicy events with a ticker: {len(events)}")

    symbols = sorted({row["symbol"] for row in events})
    placeholders = ",".join("?" for _ in symbols)
    prices = query(
        f"""
        SELECT upper(symbol) AS symbol, trade_date, close
        FROM prices_history
        WHERE isin LIKE 'NSE:%' AND upper(symbol) IN ({placeholders})
        ORDER BY symbol, trade_date
        """,
        symbols,
    )
    df = prices.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    books = {
        symbol: group.set_index("trade_date")["close"].astype(float).sort_index()
        for symbol, group in df.groupby("symbol")
    }

    abnormal = []
    for row in events:
        series = books.get(row["symbol"])
        if series is None or len(series) < 40:
            continue
        stock = forward(series, row["event_date"], 20)
        market = forward(nifty, row["event_date"], 20)
        if stock is None or market is None:
            continue
        abnormal.append({"symbol": row["symbol"], "date": row["event_date"], "car": stock - market})

    s = stats([row["car"] for row in abnormal])
    if s.get("t") is not None:
        print(
            f"  20d abnormal return vs Nifty: n={s['n']} mean={s['mean'] * 100:+.2f}% "
            f"median={s['median'] * 100:+.2f}% pos={s['pos'] * 100:.0f}% t={s['t']:+.2f}"
        )

    # Events overlap heavily within a stock, so rows are not independent. The
    # honest test averages per symbol first, then tests across symbols.
    if abnormal:
        df_ab = pd.DataFrame(abnormal)
        per_symbol = df_ab.groupby("symbol")["car"].agg(["mean", "count"])
        t_cluster = stats(per_symbol["mean"].tolist())
        print(
            f"  per-symbol mean (cluster-robust): n={t_cluster['n']} "
            f"mean={t_cluster['mean'] * 100:+.2f}% "
            f"t={t_cluster['t']:+.2f}"
            if t_cluster.get("t") is not None
            else "  per-symbol: too few symbols"
        )
        print(f"  distinct symbols={df_ab['symbol'].nunique()} dates={df_ab['date'].nunique()}")
        worst = per_symbol.sort_values("mean").head(8)
        print("  weakest symbols (mean 20d CAR):")
        for symbol, row in worst.iterrows():
            print(f"    {symbol:12s} {row['mean'] * 100:+6.1f}%  events={int(row['count'])}")


if __name__ == "__main__":
    main()
