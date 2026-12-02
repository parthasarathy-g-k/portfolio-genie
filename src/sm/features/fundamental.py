"""Fundamental ratios from normalised statements.

Inputs are plain dicts/rows so this works for EDGAR today and NSE XBRL later.
"""

from __future__ import annotations

from ..db import query


def _pct(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return 100.0 * numerator / denominator


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return numerator / denominator


def cagr(first: float | None, last: float | None, years: int) -> float | None:
    if not first or not last or years <= 0 or first <= 0 or last <= 0:
        return None
    return 100.0 * ((last / first) ** (1.0 / years) - 1.0)


def ratios(row: dict) -> dict:
    revenue = row.get("revenue")
    net_income = row.get("net_income")
    equity = row.get("equity")
    assets = row.get("total_assets")
    cfo = row.get("cfo")
    capex = row.get("capex") or 0.0
    fcf = (cfo - capex) if cfo is not None else None

    return {
        "gross_margin": _pct(row.get("gross_profit"), revenue),
        "operating_margin": _pct(row.get("operating_income"), revenue),
        "net_margin": _pct(net_income, revenue),
        "roe": _pct(net_income, equity),
        "roa": _pct(net_income, assets),
        "debt_to_equity": _ratio(row.get("total_debt"), equity),
        "cfo_to_net_income": _ratio(cfo, net_income),
        "fcf": fcf,
        "fcf_margin": _pct(fcf, revenue),
        "asset_turnover": _ratio(revenue, assets),
    }


def history(
    isin: str | None = None,
    symbol: str | None = None,
    annual_only: bool = True,
):
    clauses, params = [], []
    if isin:
        clauses.append("isin = ?")
        params.append(isin)
    if symbol:
        clauses.append("upper(symbol) = ?")
        params.append(symbol.upper())
    if not clauses:
        raise ValueError("pass isin or symbol")

    sql = "SELECT * FROM fundamentals WHERE " + " AND ".join(clauses)
    if annual_only:
        sql += " AND fiscal_period = 'FY'"
    return query(sql + " ORDER BY period_end", params)


def summary(isin: str | None = None, symbol: str | None = None) -> list[dict]:
    """Annual rows with ratios and growth, oldest first."""
    frame = history(isin=isin, symbol=symbol, annual_only=True)
    if frame.is_empty():
        return []
    rows = frame.to_dicts()
    for row in rows:
        row.update(ratios(row))

    revenues = [r.get("revenue") for r in rows]
    for index, row in enumerate(rows):
        row["revenue_growth"] = (
            _pct(revenues[index] - revenues[index - 1], revenues[index - 1])
            if index and revenues[index] is not None
            else None
        )
        row["cfo_to_net_income"] = _ratio(row.get("cfo"), row.get("net_income"))

    if len(rows) >= 2:
        span = len(rows) - 1
        rows[-1]["revenue_cagr"] = cagr(revenues[0], revenues[-1], span)
        rows[-1]["eps_cagr"] = cagr(rows[0].get("eps_diluted"), rows[-1].get("eps_diluted"), span)
    return rows
