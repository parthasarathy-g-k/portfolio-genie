"""Price history via yfinance.

Used only for indicators. End-of-day bhavcopy stays the source of truth for
settlement prices and delivery data; this table is separate so adjusted and
unadjusted series never mix.
"""

from __future__ import annotations

import datetime as dt
import math

import polars as pl
import yfinance as yf

from ..db import init_db

BENCHMARKS = {"IN": "^NSEI", "US": "^GSPC"}

_PRICE_SCHEMA = {
    "isin": pl.String,
    "symbol": pl.String,
    "trade_date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Int64,
    "source": pl.String,
}


def _write_prices(rows: list[list]) -> None:
    """Bulk insert. executemany runs one statement per row (~14 ms each), so a
    chunk of a few thousand rows would otherwise take minutes."""
    if not rows:
        return
    frame = pl.DataFrame(rows, schema=_PRICE_SCHEMA, orient="row")
    con = init_db()
    try:
        con.register("incoming_prices", frame)
        con.execute(
            """
            INSERT OR REPLACE INTO prices_history
                (isin, symbol, trade_date, open, high, low, close, volume, source)
            SELECT isin, symbol, trade_date, open, high, low, close, volume, source
            FROM incoming_prices
            """
        )
    finally:
        con.close()


def ticker_for(symbol: str, market: str = "IN") -> str:
    symbol = symbol.strip()
    if symbol.startswith("^"):
        return symbol
    return f"{symbol}.NS" if market.upper() == "IN" else symbol


def isin_for(symbol: str, market: str = "IN") -> str:
    if symbol.startswith("^"):
        return f"IDX:{symbol.lstrip('^')}"
    return f"NSE:{symbol.upper()}" if market.upper() == "IN" else f"US:{symbol.upper()}"


def ingest(symbol: str, period: str = "2y", market: str = "IN", timeout: int = 20) -> dict:
    ticker = ticker_for(symbol, market)
    frame = yf.download(ticker, period=period, progress=False, auto_adjust=True, timeout=timeout)
    if frame is None or frame.empty:
        raise ValueError(f"yfinance returned no rows for {ticker}")

    if getattr(frame.columns, "nlevels", 1) > 1:
        frame.columns = frame.columns.get_level_values(0)
    frame = frame.rename(columns=str.lower)
    frame = frame.dropna(subset=["close"])

    isin = isin_for(symbol, market)
    rows = []
    for index, row in frame.iterrows():
        day = index.date() if hasattr(index, "date") else dt.date.fromisoformat(str(index)[:10])
        rows.append(
            [
                isin,
                symbol.upper(),
                day,
                _float(row.get("open")),
                _float(row.get("high")),
                _float(row.get("low")),
                _float(row.get("close")),
                int(row["volume"]) if row.get("volume") == row.get("volume") else None,
                "yfinance",
            ]
        )

    _write_prices(rows)

    return {
        "symbol": symbol.upper(),
        "ticker": ticker,
        "rows": len(rows),
        "first": rows[0][2],
        "last": rows[-1][2],
    }


def _rows_for(symbol: str, frame, market: str) -> list[list]:
    if frame is None or frame.empty:
        return []
    frame = frame.rename(columns=str.lower)
    frame = frame.dropna(subset=["close"])
    isin = isin_for(symbol, market)
    rows = []
    for index, row in frame.iterrows():
        day = index.date() if hasattr(index, "date") else dt.date.fromisoformat(str(index)[:10])
        rows.append(
            [
                isin,
                symbol.upper(),
                day,
                _float(row.get("open")),
                _float(row.get("high")),
                _float(row.get("low")),
                _float(row.get("close")),
                int(row["volume"]) if row.get("volume") == row.get("volume") else None,
                "yfinance",
            ]
        )
    return rows


def _download_chunk(
    symbols: list[str], period: str, market: str, timeout: int = 20
) -> tuple[int, int]:
    tickers = {symbol: ticker_for(symbol, market) for symbol in symbols}
    data = yf.download(
        list(tickers.values()),
        period=period,
        group_by="ticker",
        threads=True,
        progress=False,
        auto_adjust=True,
        timeout=timeout,
    )
    if data is None or data.empty:
        return 0, 0

    multi = getattr(data.columns, "nlevels", 1) > 1
    top_level = set(data.columns.get_level_values(0)) if multi else set()
    rows: list[list] = []
    loaded = 0
    for symbol, ticker in tickers.items():
        if multi:
            if ticker not in top_level:
                continue
            frame = data[ticker]
        else:
            frame = data
        symbol_rows = _rows_for(symbol, frame, market)
        if symbol_rows:
            loaded += 1
            rows.extend(symbol_rows)

    if rows:
        _write_prices(rows)
    return loaded, len(rows)


def ingest_many(
    symbols: list[str],
    period: str = "2y",
    market: str = "IN",
    chunk_size: int = 10,
    timeout: int = 20,
) -> dict:
    """Chunked batch download: one request per chunk, resumable, bounded memory."""
    clean = []
    for symbol in symbols:
        symbol = symbol.strip()
        if symbol and symbol not in clean:
            clean.append(symbol)
    if not clean:
        raise ValueError("no symbols supplied")

    loaded = 0
    rows = 0
    errors: list[str] = []
    for start in range(0, len(clean), chunk_size):
        chunk = clean[start : start + chunk_size]
        try:
            chunk_loaded, chunk_rows = _download_chunk(chunk, period, market, timeout)
        except Exception as exc:  # noqa: BLE001 - one bad batch must not stop the run
            errors.append(f"chunk {start // chunk_size + 1}: {exc}")
            print(
                f"  chunk {start // chunk_size + 1}: failed ({exc})",
                flush=True,
            )
            continue
        loaded += chunk_loaded
        rows += chunk_rows
        print(
            f"  chunk {start // chunk_size + 1}: "
            f"{len(chunk)} requested, {chunk_loaded} loaded, {chunk_rows} rows",
            flush=True,
        )

    if not rows:
        raise ValueError(
            "batch produced no usable rows" + (f" ({'; '.join(errors[:3])})" if errors else "")
        )

    return {
        "requested": len(clean),
        "loaded": loaded,
        "rows": rows,
        "errors": errors,
    }


def _float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def ingest_benchmark(market: str = "IN", period: str = "2y") -> dict:
    symbol = BENCHMARKS.get(market.upper())
    if not symbol:
        raise ValueError(f"no benchmark configured for market {market}")
    return ingest(symbol, period=period, market=market)
