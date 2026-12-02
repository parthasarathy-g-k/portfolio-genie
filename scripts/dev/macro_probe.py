"""Probe free macro series via yfinance."""

from __future__ import annotations

import yfinance as yf

SERIES = {
    "US10Y": "^TNX",
    "DXY": "DX-Y.NYB",
    "BRENT": "BZ=F",
    "USDINR": "INR=X",
    "GOLD": "GC=F",
}

for name, ticker in SERIES.items():
    frame = yf.download(ticker, period="1y", progress=False, auto_adjust=False)
    if frame is None or frame.empty:
        print(f"{name:<8} {ticker:<12} NO DATA")
        continue
    if getattr(frame.columns, "nlevels", 1) > 1:
        frame.columns = frame.columns.get_level_values(0)
    close = frame["Close"].dropna()
    print(
        f"{name:<8} {ticker:<12} rows={len(close):>3} "
        f"last={close.iloc[-1]:.4f} first={close.iloc[0]:.4f}"
    )
