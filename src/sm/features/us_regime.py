"""US market regime: S&P 500 trend, VIX, drawdown, S&P 500 constituent breadth."""

from __future__ import annotations

from ..db import init_db, query
from .regime import score_regime
from .technical import load_history


def _breadth() -> tuple[float | None, int]:
    # Only S&P 500 members count. Held ETFs and commodity trusts would otherwise
    # move the breadth reading without being part of the index it describes.
    frame = query(
        """
        SELECT p.symbol, p.trade_date, p.close
        FROM prices_history p
        JOIN index_constituents c
          ON upper(p.symbol) = upper(c.symbol) AND upper(c.index_name) = 'S&P 500'
        WHERE p.isin LIKE 'US:%'
        ORDER BY p.symbol, p.trade_date
        """
    )
    if frame.is_empty():
        return None, 0
    rows = frame.to_dicts()
    books: dict[str, list[float]] = {}
    for row in rows:
        books.setdefault(row["symbol"], []).append(float(row["close"]))
    above = 0
    total = 0
    for closes in books.values():
        if len(closes) < 200:
            continue
        total += 1
        if closes[-1] > sum(closes[-200:]) / 200:
            above += 1
    if total < 5:
        return None, total
    return 100.0 * above / total, total


def run() -> dict:
    index = load_history("^GSPC")
    if index is None or len(index) < 200:
        raise ValueError(
            "S&P 500 history missing — run `sm ingest prices --symbol ^GSPC --market US`"
        )

    close_series = index["close"].astype(float)
    close = float(close_series.iloc[-1])
    sma50 = float(close_series.rolling(50).mean().iloc[-1])
    sma200 = float(close_series.rolling(200).mean().iloc[-1])
    drawdown = float(close / close_series.tail(252).max() - 1.0)

    vix = load_history("^VIX")
    vix_last = vix_percentile = None
    if vix is not None and len(vix) >= 60:
        values = vix["close"].astype(float)
        vix_last = float(values.iloc[-1])
        vix_percentile = 100.0 * float((values.tail(252) <= vix_last).mean())

    breadth, breadth_n = _breadth()
    scored = score_regime(close, sma50, sma200, breadth, vix_percentile, drawdown)

    result = {
        "as_of": index.index[-1].date(),
        "index_close": close,
        "sma50": sma50,
        "sma200": sma200,
        "drawdown_52w": drawdown,
        "vix": vix_last,
        "vix_percentile": vix_percentile,
        "breadth": breadth,
        "breadth_n": breadth_n,
        **scored,
    }

    con = init_db()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO us_regime_daily
                (trade_date, index_close, sma50, sma200, drawdown_52w, vix,
                 vix_percentile, breadth, score, state)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            [
                result["as_of"],
                result["index_close"],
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
