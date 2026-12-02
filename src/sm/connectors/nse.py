"""NSE end-of-day bhavcopy ingestion.

Free and bulk. Note: NSE blocks clients without browser-like headers, so this
connector is deliberately conservative (one request per trading day, cached raw).

v1 keys prices by ``NSE:<symbol>`` until the instruments/ISIN master is loaded.
"""

from __future__ import annotations

import csv
import datetime as dt
import io

import httpx
import polars as pl
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings
from ..db import init_db

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/vnd.ms-excel,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


def url_for(day: dt.date) -> str:
    return f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
def fetch(day: dt.date) -> str:
    with httpx.Client(timeout=90, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url_for(day))
        response.raise_for_status()
        if "SYMBOL" not in response.text[:2000].upper():
            raise RuntimeError(f"unexpected bhavcopy payload for {day}")
        return response.text


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    value = value.strip().replace(",", "")
    if not value or value == "-":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse(text: str) -> pl.DataFrame:
    reader = csv.reader(io.StringIO(text))
    try:
        header = [cell.strip().upper() for cell in next(reader)]
    except StopIteration as exc:
        raise ValueError("empty bhavcopy") from exc
    index = {name: i for i, name in enumerate(header)}

    def get(row: list[str], key: str) -> str | None:
        i = index.get(key)
        return row[i] if i is not None and i < len(row) else None

    rows: list[dict] = []
    for row in reader:
        if not row or len(row) < len(header):
            continue
        if (get(row, "SERIES") or "").strip().upper() != "EQ":
            continue
        symbol = (get(row, "SYMBOL") or "").strip()
        date_raw = (get(row, "DATE1") or "").strip()
        close = _num(get(row, "CLOSE_PRICE"))
        if not symbol or close is None:
            continue
        try:
            trade_date = dt.datetime.strptime(date_raw, "%d-%b-%Y").date()
        except ValueError:
            continue
        volume = _num(get(row, "TTL_TRD_QNTY"))
        delivery = _num(get(row, "DELIV_QTY"))
        rows.append(
            {
                "isin": f"NSE:{symbol}",
                "symbol": symbol,
                "trade_date": trade_date,
                "open": _num(get(row, "OPEN_PRICE")),
                "high": _num(get(row, "HIGH_PRICE")),
                "low": _num(get(row, "LOW_PRICE")),
                "close": close,
                "prev_close": _num(get(row, "PREV_CLOSE")),
                "volume": int(volume) if volume is not None else None,
                "turnover_lacs": _num(get(row, "TURNOVER_LACS")),
                "delivery_qty": int(delivery) if delivery is not None else None,
                "delivery_pct": _num(get(row, "DELIV_PER")),
            }
        )
    if not rows:
        raise ValueError("bhavcopy contained no EQ rows")
    return pl.DataFrame(rows).with_columns(pl.col("trade_date").cast(pl.Date))


def ingest(day: dt.date | None = None) -> dict:
    day = day or dt.date.today()
    text = fetch(day)
    raw_path = settings.raw_dir / "nse" / "bhavcopy" / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}.csv"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(text, encoding="utf-8")

    frame = parse(text)
    con = init_db()
    try:
        con.execute("DELETE FROM prices_daily WHERE trade_date = ?", [day])
        con.register("incoming", frame)
        con.execute(
            """
            INSERT INTO prices_daily
                (isin, symbol, trade_date, open, high, low, close, prev_close, volume,
                 turnover_lacs, delivery_qty, delivery_pct, source)
            SELECT isin, symbol, trade_date, open, high, low, close, prev_close, volume,
                   turnover_lacs, delivery_qty, delivery_pct, 'nse_bhavcopy'
            FROM incoming
            """
        )
        con.execute(
            "INSERT INTO data_health (dataset, rows, max_date, status, note) VALUES (?,?,?,?,?)",
            ["prices_daily", frame.height, day, "ok", raw_path.name],
        )
    finally:
        con.close()

    return {"rows": frame.height, "date": str(day), "raw": str(raw_path)}
