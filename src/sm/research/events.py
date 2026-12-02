"""Event log and reaction engine.

Answers one question: when this kind of event happened before, what did the
market actually do? It is a base-rate tool, not a forecast.

The hard rule learned from the proof of concept: event rows are not independent.
Ten events for one stock are one observation, not ten. Every study therefore
reports the pooled t (for contrast) and the cluster-robust t (for truth), and
refuses to draw a conclusion from fewer than 20 independent units.

Method:
  estimation window = 120 trading days ending 10 days before the event
  model             = r_i = alpha + beta * r_m + e   (market model)
  event window      = first close strictly after the event, then N days
  abnormal return   = r_i - (alpha + beta * r_m)
  CAR               = sum of abnormal returns over the window
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math

import numpy as np
import pandas as pd

from ..db import init_db, query

DEFAULT_ESTIMATION = 120
DEFAULT_GAP = 10
MIN_UNITS = 20
BENCHMARK = {"IN": "^NSEI", "US": "^GSPC"}

PRICE_PREFIX = {"IN": "NSE:%", "US": "US:%"}


# ---------------------------------------------------------------- data access


def _series(symbol: str) -> pd.Series | None:
    frame = query(
        """
        SELECT trade_date, close FROM prices_history
        WHERE upper(symbol) = ? AND close IS NOT NULL
        ORDER BY trade_date
        """,
        [symbol.upper()],
    )
    if frame.is_empty():
        return None
    df = frame.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    series = df.set_index("trade_date")["close"].astype(float).sort_index()
    series = series[series > 0]
    # The same symbol can appear under two ISINs (index list and holdings), which
    # duplicates dates and breaks alignment.
    series = series[~series.index.duplicated(keep="last")]
    return series if len(series) >= 60 else None


def _aligned(stock: pd.Series, bench: pd.Series) -> pd.DataFrame:
    frame = pd.concat([stock.rename("s"), bench.rename("b")], axis=1, join="inner").dropna()
    return frame.sort_index()


def _position(frame: pd.DataFrame, when: dt.date) -> int | None:
    """First close strictly after the event date."""
    return int(frame.index.searchsorted(pd.Timestamp(when), side="right"))


# ---------------------------------------------------------------- statistics


def market_model(
    stock_returns: np.ndarray, bench_returns: np.ndarray
) -> tuple[float, float, float] | None:
    """OLS market model. Returns (alpha, beta, residual sigma)."""
    if len(stock_returns) < 30 or len(stock_returns) != len(bench_returns):
        return None
    design = np.column_stack([np.ones(len(bench_returns)), bench_returns])
    try:
        coefficients, *_ = np.linalg.lstsq(design, stock_returns, rcond=None)
    except np.linalg.LinAlgError:
        return None
    alpha, beta = float(coefficients[0]), float(coefficients[1])
    residuals = stock_returns - (alpha + beta * bench_returns)
    sigma = float(np.std(residuals, ddof=2)) if len(residuals) > 2 else 0.0
    if not math.isfinite(sigma) or sigma <= 0:
        return None
    return alpha, beta, sigma


def reaction(
    stock: pd.Series,
    bench: pd.Series,
    when: dt.date,
    window: int = 1,
    estimation: int = DEFAULT_ESTIMATION,
    gap: int = DEFAULT_GAP,
) -> dict | None:
    """Abnormal return around one event for one instrument."""
    frame = _aligned(stock, bench)
    if len(frame) < estimation + gap + window + 5:
        return None
    returns = frame.pct_change().dropna()
    pos = _position(frame, when)
    if pos is None or pos < 1:
        return None
    # returns.iloc[j] is frame.iloc[j + 1] because the first return is dropped.
    ret_pos = pos - 1

    start = ret_pos - gap - estimation
    stop = ret_pos - gap
    if start < 0 or stop >= len(returns) or ret_pos + window > len(returns):
        return None

    estimate = returns.iloc[start:stop]
    model = market_model(estimate["s"].to_numpy(dtype=float), estimate["b"].to_numpy(dtype=float))
    if model is None:
        return None
    alpha, beta, sigma = model

    event = returns.iloc[ret_pos : ret_pos + window]
    if len(event) < window:
        return None

    expected = alpha + beta * event["b"].to_numpy(dtype=float)
    abnormal = event["s"].to_numpy(dtype=float) - expected
    car = float(abnormal.sum())
    raw = float((1.0 + event["s"]).prod() - 1.0)
    bench_return = float((1.0 + event["b"]).prod() - 1.0)
    z = car / (sigma * math.sqrt(window)) if sigma > 0 else None

    return {
        "car": car,
        "raw": raw,
        "benchmark": bench_return,
        "expected": float(expected.sum()),
        "z": z,
        "alpha": alpha,
        "beta": beta,
    }


def _t(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None and math.isfinite(v)]
    if len(clean) < 3:
        return None
    array = np.asarray(clean, dtype=float)
    sd = float(np.std(array, ddof=1))
    if sd == 0:
        return None
    return float(np.mean(array) / (sd / math.sqrt(len(clean))))


def _stats(values: list[float]) -> dict:
    clean = [v for v in values if v is not None and math.isfinite(v)]
    if not clean:
        return {"n": 0}
    array = np.asarray(clean, dtype=float)
    return {
        "n": len(clean),
        "mean": float(np.mean(array)),
        "median": float(np.median(array)),
        "hit": float((array > 0).mean()),
        "t": _t(clean),
    }


def verdict(units: int, t_cluster: float | None, halves: tuple[float | None, float | None]) -> str:
    if units < MIN_UNITS:
        return "insufficient sample"
    if t_cluster is None or abs(t_cluster) < 2.0:
        return "no distinguishable effect"
    first, second = halves
    if first is None or second is None or first * second <= 0:
        return "suggestive (unstable)"
    return "robust in this sample"


# ---------------------------------------------------------------- event store


def _event_id(source: str, payload: str) -> str:
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"{source}:{digest}"


def sync_from_existing() -> dict:
    """Fold macro_events and policy_events into the unified events table."""
    rows: list[list] = []

    macro = query(
        """
        SELECT event_id, dimension, country, event_date, event_type, symbol,
               note, source_url
        FROM macro_events
        """
    )
    for item in macro.to_dicts() if not macro.is_empty() else []:
        symbols = [
            part.strip().upper()
            for part in str(item.get("symbol") or "").replace(",", ";").split(";")
            if part.strip()
        ]
        market = {"IN": "IN", "US": "US"}.get(str(item.get("country") or "").upper(), "GLOBAL")
        base = {
            "event_date": item["event_date"],
            "known_at": item["event_date"],
            "category": (item.get("dimension") or "macro"),
            "event_type": (item.get("event_type") or "macro"),
            "title": (item.get("note") or item.get("event_type") or "macro event")[:400],
            "detail": item.get("note"),
            "source": "macro_events",
            "source_url": item.get("source_url"),
        }
        if symbols:
            for symbol in symbols:
                rows.append(
                    [
                        _event_id("macro", f"{item['event_id']}|{symbol}"),
                        base["event_date"],
                        base["known_at"],
                        "symbol",
                        market,
                        symbol,
                        None,
                        base["category"],
                        base["event_type"],
                        base["title"],
                        base["detail"],
                        None,
                        base["source"],
                        base["source_url"],
                        f"{base['category']}|{base['event_date']}",
                    ]
                )
        else:
            rows.append(
                [
                    _event_id("macro", str(item["event_id"])),
                    base["event_date"],
                    base["known_at"],
                    "market",
                    market,
                    None,
                    None,
                    base["category"],
                    base["event_type"],
                    base["title"],
                    base["detail"],
                    None,
                    base["source"],
                    base["source_url"],
                    f"{base['category']}|{base['event_date']}",
                ]
            )

    policy = query(
        """
        SELECT event_id, symbol, event_type, event_date, amount, note, source_url
        FROM policy_events WHERE symbol IS NOT NULL
        """
    )
    for item in policy.to_dicts() if not policy.is_empty() else []:
        symbol = str(item["symbol"]).upper()
        rows.append(
            [
                _event_id("policy", str(item["event_id"])),
                item["event_date"],
                item["event_date"],
                "symbol",
                "IN",
                symbol,
                None,
                "policy",
                (item.get("event_type") or "policy"),
                (item.get("note") or "policy event")[:400],
                item.get("note"),
                None,
                "policy_events",
                item.get("source_url"),
                f"policy|{item['event_date']}",
            ]
        )

    con = init_db()
    try:
        if rows:
            con.executemany(
                """
                INSERT OR REPLACE INTO events
                    (event_id, event_date, known_at, scope, market, symbol, sector,
                     category, event_type, title, detail, expectation, source,
                     source_url, cluster_key)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                rows,
            )
    finally:
        con.close()
    return {"rows": len(rows)}


def add_event(
    event_date: dt.date,
    category: str,
    event_type: str,
    title: str,
    *,
    symbol: str | None = None,
    market: str = "IN",
    detail: str | None = None,
    source: str = "manual",
    source_url: str | None = None,
    event_key: str | None = None,
) -> str:
    event_id = _event_id(
        source,
        event_key or f"{category}|{event_type}|{event_date}|{symbol}|{title}",
    )
    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO events
                (event_id, event_date, known_at, scope, market, symbol, sector,
                 category, event_type, title, detail, expectation, source,
                 source_url, cluster_key)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                event_id,
                event_date,
                event_date,
                "symbol" if symbol else "market",
                market.upper(),
                symbol.upper() if symbol else None,
                None,
                category,
                event_type,
                title,
                detail,
                None,
                source,
                source_url,
                f"{category}|{event_date}",
            ],
        )
    finally:
        con.close()
    return event_id


def recent(days: int = 30, market: str | None = None) -> list[dict]:
    cutoff = dt.date.today() - dt.timedelta(days=days)
    sql = "SELECT * FROM events WHERE event_date >= ? AND event_date <= current_date"
    params: list = [cutoff]
    if market:
        sql += " AND market = ?"
        params.append(market.upper())
    sql += " ORDER BY event_date DESC, category"
    frame = query(sql, params)
    return frame.to_dicts() if not frame.is_empty() else []


def upcoming(days: int = 60) -> list[dict]:
    today = dt.date.today()
    frame = query(
        """
        SELECT * FROM events
        WHERE event_date > ? AND event_date <= ?
        ORDER BY event_date
        """,
        [today, today + dt.timedelta(days=days)],
    )
    return frame.to_dicts() if not frame.is_empty() else []


# ---------------------------------------------------------------- studies


def _load_events(category: str | None, event_type: str | None, limit: int) -> list[dict]:
    sql = "SELECT * FROM events WHERE event_date <= current_date"
    params: list = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    if event_type:
        sql += " AND event_type = ?"
        params.append(event_type)
    # Most recent first: with tens of thousands of filings a cap is necessary,
    # and the recent regime is more relevant than the oldest rows.
    sql += " ORDER BY event_date DESC LIMIT ?"
    params.append(limit)
    frame = query(sql, params)
    return frame.to_dicts() if not frame.is_empty() else []


def _unconditional(bench: pd.Series, window: int) -> float | None:
    returns = bench.pct_change().dropna()
    if len(returns) < window * 10:
        return None
    step = window
    values = []
    for start in range(0, len(returns) - window, step):
        chunk = returns.iloc[start : start + window]
        values.append(float((1.0 + chunk).prod() - 1.0))
    return float(np.mean(values)) if values else None


def study(
    category: str | None = None,
    event_type: str | None = None,
    window: int = 1,
    market: str = "IN",
    limit: int = 2000,
    exclude_confounded: bool = False,
) -> dict:
    market = market.upper()
    bench_symbol = BENCHMARK.get(market)
    if not bench_symbol:
        raise ValueError(f"unknown market {market}")
    bench = _series(bench_symbol)
    if bench is None:
        raise ValueError(f"no benchmark history for {bench_symbol}")

    if not category and not event_type:
        raise ValueError(
            "pick a category or event type, e.g. `--event-type mpc_decision` "
            "or `--category policy`; studying every row would mix observations "
            "and forecasts into the sample"
        )
    events = _load_events(category, event_type, limit)
    if not events:
        raise ValueError("no events in the store — run `sm ingest events` first")

    cache: dict[str, pd.Series | None] = {}
    records = []
    for event in events:
        symbol = event.get("symbol")
        scope = event.get("scope") or ("symbol" if symbol else "market")
        if scope == "symbol":
            if symbol not in cache:
                cache[symbol] = _series(symbol)
            stock = cache[symbol]
            if stock is None:
                continue
            measured = reaction(stock, bench, event["event_date"], window)
            if measured is None:
                continue
            record = {
                "event_id": event["event_id"],
                "date": event["event_date"],
                "symbol": symbol,
                "cluster": symbol,
                "mode": "abnormal",
                "car": measured["car"],
                "raw": measured["raw"],
                "bench": measured["benchmark"],
                "z": measured["z"],
            }
        else:
            measured = reaction(bench, bench, event["event_date"], window)
            if measured is None:
                continue
            record = {
                "event_id": event["event_id"],
                "date": event["event_date"],
                "symbol": bench_symbol,
                "cluster": event["event_date"].isoformat(),
                "mode": "raw",
                "car": measured["raw"],
                "raw": measured["raw"],
                "bench": measured["benchmark"],
                "z": None,
            }
        records.append(record)

    if not records:
        raise ValueError("no measurable reactions — need price history covering the event dates")

    data = pd.DataFrame(records)

    # A cumulative abnormal return beyond +/-200% over a short window is a
    # split or a bad tick, not a market reaction. Drop and count it.
    before = len(data)
    data = data[data["car"].abs() <= 2.0]
    dropped = before - len(data)
    if data.empty:
        raise ValueError("every reaction was an extreme outlier; check prices")

    # Confounding flag: another event for the same symbol within +/-5 days.
    data["confounded"] = False
    if data["mode"].eq("abnormal").any():
        symbol_rows = data[data["mode"] == "abnormal"].copy()
        symbol_rows["date_ord"] = pd.to_datetime(symbol_rows["date"]).map(dt.date.toordinal)
        counts = []
        for _, row in symbol_rows.iterrows():
            same = symbol_rows[
                (symbol_rows["symbol"] == row["symbol"])
                & (symbol_rows["date_ord"].between(row["date_ord"] - 5, row["date_ord"] + 5))
            ]
            counts.append(len(same) - 1)
        symbol_rows["confounded"] = [c > 0 for c in counts]
        data.loc[symbol_rows.index, "confounded"] = symbol_rows["confounded"]

    if exclude_confounded:
        mask = ~data["confounded"].fillna(False).astype(bool)
        data = data[mask]
        if data.empty:
            raise ValueError("all events were confounded; nothing left to study")

    mode = "abnormal" if (data["mode"] == "abnormal").any() else "raw"

    clusters = data.groupby("cluster")["car"].mean().dropna().sort_values()
    cluster_values = clusters.tolist()
    pooled = _stats(data["car"].tolist())
    robust = _stats(cluster_values)
    # BMP assumes one observation per firm. With repeating events for the same
    # stock it inherits the pseudo-replication it is meant to avoid, so it is
    # only reported when every unit is a single event.
    bmp = (
        _t(data["z"].dropna().tolist())
        if mode == "abnormal" and len(data) == len(clusters) and data["z"].notna().any()
        else None
    )

    # Half-sample stability on the cluster means, ordered by the cluster's
    # earliest event date.
    first_date = data.groupby("cluster")["date"].min()
    ordered = clusters.index.tolist()
    ordered.sort(key=lambda key: first_date.get(key, dt.date.min))
    half = len(ordered) // 2
    halves = (
        float(clusters.loc[ordered[:half]].mean()) if half else None,
        float(clusters.loc[ordered[half:]].mean()) if len(ordered) > half else None,
    )

    result = {
        "category": category,
        "event_type": event_type,
        "window": window,
        "market": market,
        "mode": mode,
        "events": len(data),
        "units": len(clusters),
        "confounded": int(data["confounded"].fillna(False).sum()),
        "dropped": int(dropped),
        "pooled_mean": pooled.get("mean"),
        "pooled_t": pooled.get("t"),
        "mean_car": robust.get("mean"),
        "median_car": robust.get("median"),
        "hit_rate": robust.get("hit"),
        "t_cluster": robust.get("t"),
        "t_bmp": bmp,
        "unconditional": _unconditional(bench, window) if mode == "raw" else None,
        "verdict": verdict(len(clusters), robust.get("t"), halves),
        "halves": halves,
    }

    con = init_db()
    try:
        con.execute(
            """
            INSERT INTO event_studies
                (run_at, category, event_type, window_days, events, units,
                 mean_car, median_car, hit_rate, t_cross, t_bmp, t_cluster,
                 unconditional, verdict)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                dt.datetime.now(),
                category,
                event_type,
                window,
                result["events"],
                result["units"],
                result["mean_car"],
                result["median_car"],
                result["hit_rate"],
                result["pooled_t"],
                result["t_bmp"],
                result["t_cluster"],
                result["unconditional"],
                result["verdict"],
            ],
        )
    finally:
        con.close()

    return result


CATEGORY_PRIORITY = {
    "earnings": 0,
    "order": 1,
    "dividend": 2,
    "fundraise": 3,
    "mna": 4,
    "credit": 5,
    "governance": 6,
    "board": 7,
    "policy": 8,
    "corporate": 9,
}

# For display ordering: macro and policy outrank single-company filings.
IMPORTANCE = {
    "rates": 0,
    "policy": 1,
    "geopolitics": 2,
    "flows": 3,
    "macroeconomy": 4,
    "earnings": 5,
    "order": 6,
    "dividend": 7,
    "credit": 8,
    "mna": 9,
    "fundraise": 10,
    "governance": 11,
    "board": 12,
    "corporate": 13,
}


def priority(event: dict) -> tuple[int, int]:
    """Market-wide macro first, then company filings."""
    scope_rank = 0 if (event.get("scope") == "market") else 1
    return (scope_rank, IMPORTANCE.get(event.get("category") or "", 99))


def dedupe_by_date(events: list[dict], limit: int) -> list[dict]:
    """One event per date, keeping the more specific category."""
    ordered = sorted(
        events,
        key=lambda event: (
            event["event_date"],
            CATEGORY_PRIORITY.get(event.get("category") or "", 99),
        ),
    )
    seen: set[dt.date] = set()
    kept: list[dict] = []
    for event in ordered:
        day = event["event_date"]
        if day in seen:
            continue
        seen.add(day)
        kept.append(event)
    return list(reversed(kept))[:limit]


def symbol_history(symbol: str, window: int = 20, limit: int = 40) -> list[dict]:
    """Events for one symbol, each with its own measured reaction.

    The same real-world event can be captured twice (a policy row and an NSE
    announcement on the same day). Collapse to one event per date, keeping the
    more specific category.
    """
    symbol = symbol.upper()
    frame = query(
        """
        SELECT * FROM events
        WHERE upper(symbol) = ? AND event_date <= current_date
        ORDER BY event_date DESC LIMIT ?
        """,
        [symbol, limit * 3],
    )
    if frame.is_empty():
        return []
    events = dedupe_by_date(frame.to_dicts(), limit)

    bench = _series(BENCHMARK["IN"])
    stock = _series(symbol)
    if bench is None or stock is None:
        return [{"event": event, "reaction": None} for event in events]

    out = []
    for event in events:
        measured = reaction(stock, bench, event["event_date"], window)
        out.append({"event": event, "reaction": measured})
    return out
