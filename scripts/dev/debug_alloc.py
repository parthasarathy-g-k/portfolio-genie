"""Debug the current-holdings allocation universe."""

from __future__ import annotations

from sm.db import query
from sm.portfolio.allocation import holdings, price_matrix, volatility

held = holdings() or {}
print("holdings:", {k: round(v, 4) for k, v in held.items()})

rows = query(
    "SELECT symbol, count(*) AS n FROM prices_history WHERE isin LIKE 'NSE:%' GROUP BY symbol ORDER BY symbol"
).to_dicts()
available = {row["symbol"]: row["n"] for row in rows}
print("\nhistory rows for held:")
for symbol in held:
    print(f"  {symbol:<14} {available.get(symbol.upper(), 0)}")

pivot = price_matrix(list(held))
if pivot is None:
    print("\npivot: None")
else:
    print("\npivot shape:", pivot.shape)
    print("columns:", list(pivot.columns))
    vols, returns = volatility(pivot)
    print("vols:", {k: round(v, 3) for k, v in vols.items()})
