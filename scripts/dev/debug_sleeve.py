"""Debug why the fund sleeve is missing from cross-sleeve."""

from __future__ import annotations

import pandas as pd

from sm.db import query
from sm.importers import mf

rows = mf.valuation()
print("fund valuation rows:", len(rows))
if rows:
    print("first:", {k: rows[0][k] for k in ("scheme_code", "value", "nav")})

codes = [row["scheme_code"] for row in rows]
placeholders = ",".join("?" for _ in codes)
frame = query(
    f"SELECT scheme_code, nav_date, nav FROM mf_nav WHERE scheme_code IN ({placeholders})",
    codes,
)
print("nav rows:", frame.height)
df = frame.to_pandas()
df["nav_date"] = pd.to_datetime(df["nav_date"])
pivot = df.pivot_table(index="nav_date", columns="scheme_code", values="nav", aggfunc="last")
print("pivot:", pivot.shape, pivot.index.min(), pivot.index.max())
print("columns:", list(pivot.columns)[:5])
print("tail rows:", len(pivot.tail(253)))
print("null counts head:", pivot.tail(253).isna().sum().sort_values(ascending=False).head())

from sm.portfolio import cross_sleeve

weights = {row["scheme_code"]: row["value"] for row in rows}
trimmed = pivot.tail(253).ffill().dropna(axis=1, thresh=int(0.6 * len(pivot)))
print("trimmed:", trimmed.shape)
series = cross_sleeve._weighted(trimmed, weights)
if series is None:
    print("_weighted -> None")
else:
    print("_weighted:", len(series), series.index.min(), series.index.max())
