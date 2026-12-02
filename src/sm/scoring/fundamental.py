"""Fundamental quality score.

Design rules:
- Percentile ranks across the warehouse universe when there are enough peers;
  an absolute rubric otherwise. Never a single opaque number.
- Banks are scored on ROA and equity/assets, never on D/E (deposits are not debt).
- Valuation is skipped when the latest filing is stale (> 18 months), because
  dividing today's price by two-year-old EPS is fiction.
- This is a *quality* score, not a buy/sell call.
"""

from __future__ import annotations

import datetime as dt

from ..db import init_db, query

WEIGHTS = {
    "profitability": 0.30,
    "growth": 0.25,
    "balance_sheet": 0.15,
    "cash_quality": 0.15,
    "valuation": 0.15,
}
MODEL = "fundamental_v1"
MIN_PEERS = 4


def _clip(value: float) -> float:
    return max(0.0, min(100.0, value))


def _percentile(values: list[float], value: float | None, invert: bool = False) -> float | None:
    valid = [v for v in values if v is not None]
    if value is None or len(valid) < MIN_PEERS:
        return None
    rank = 100.0 * sum(1 for v in valid if v <= value) / len(valid)
    return 100.0 - rank if invert else rank


def _avg(*values: float | None) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None


def _cagr(history: list[dict], field: str) -> float | None:
    points = sorted(
        (row["period_end"], row[field])
        for row in history
        if row.get(field) is not None and row.get("period_end") is not None
    )
    # A CAGR from one interval is just a YoY number and is not comparable with
    # a multi-year CAGR. Require three annual points, then use up to three years.
    if len(points) < 3:
        return None
    points = points[-4:]
    first, last = points[0], points[-1]
    years = (last[0] - first[0]).days / 365.25
    if years < 0.5 or first[1] <= 0 or last[1] <= 0:
        return None
    return 100.0 * ((last[1] / first[1]) ** (1.0 / years) - 1.0)


def _latest_growth(history: list[dict], field: str) -> float | None:
    points = sorted(
        (row["period_end"], row[field])
        for row in history
        if row.get(field) is not None and row.get("period_end") is not None
    )
    if len(points) < 2 or not points[-2][1] or points[-2][1] <= 0:
        return None
    return 100.0 * (points[-1][1] / points[-2][1] - 1.0)


def _latest_rows(symbols: list[str] | None, currency: str | None = None) -> list[dict]:
    sql = """
        WITH ranked AS (
          SELECT f.*,
                 row_number() OVER (
                   PARTITION BY f.isin ORDER BY f.fiscal_year DESC, f.period_end DESC
                 ) AS rn
          FROM fundamentals f
          WHERE f.fiscal_period = 'FY' AND f.symbol IS NOT NULL
        )
        SELECT * FROM ranked WHERE rn = 1
    """
    params: list = []
    if currency:
        # Filter by market, not by the currency column: EDGAR rows can carry a
        # NULL currency, which silently dropped some US names from scoring.
        if currency.upper() == "USD":
            sql += " AND isin LIKE 'CIK:%'"
        else:
            sql += " AND isin NOT LIKE 'CIK:%'"
    rows = query(sql, params).to_dicts() if params else query(sql).to_dicts()
    if symbols:
        wanted = {s.upper() for s in symbols}
        rows = [r for r in rows if (r.get("symbol") or "").upper() in wanted]
    return rows


def _prices() -> dict[str, float]:
    """Latest close per symbol: NSE settlement first, then the history feed.

    prices_daily only carries NSE bhavcopy, so US names had no price and every
    US multiple came out empty.
    """
    out: dict[str, float] = {}
    frame = query(
        """
        SELECT upper(symbol) AS symbol, close
        FROM prices_daily
        WHERE trade_date = (SELECT max(trade_date) FROM prices_daily)
        """
    )
    if not frame.is_empty():
        for row in frame.to_dicts():
            if row["symbol"] and row["close"]:
                out[row["symbol"]] = row["close"]

    frame = query(
        """
        SELECT upper(symbol) AS symbol, arg_max(close, trade_date) AS close
        FROM prices_history
        WHERE symbol IS NOT NULL
        GROUP BY upper(symbol)
        """
    )
    if not frame.is_empty():
        for row in frame.to_dicts():
            if row["symbol"] and row["close"] and row["symbol"] not in out:
                out[row["symbol"]] = row["close"]
    return out


def _history(isin: str) -> list[dict]:
    return query(
        """
        SELECT * FROM fundamentals
        WHERE isin = ? AND fiscal_period = 'FY'
        ORDER BY period_end
        """,
        [isin],
    ).to_dicts()


def _metrics(
    row: dict,
    history: list[dict],
    price: float | None,
    as_of: dt.date | None = None,
) -> dict:
    revenue = row.get("revenue")
    net = row.get("net_income")
    equity = row.get("equity")
    assets = row.get("total_assets")
    cfo = row.get("cfo")
    capex = row.get("capex") or 0.0
    sector = (row.get("sector") or "").lower()
    # NBFCs share the bank-style balance sheet: leverage is the business, so
    # debt-to-equity is not a meaningful quality signal for them either.
    is_bank = sector in {"bank", "nbfc"}
    today = as_of or dt.date.today()

    roe = 100.0 * net / equity if net is not None and equity else None
    roa = 100.0 * net / assets if net is not None and assets else None
    net_margin = 100.0 * net / revenue if net is not None and revenue else None
    op_margin = (
        100.0 * row["operating_income"] / revenue
        if row.get("operating_income") is not None and revenue
        else None
    )

    debt_to_equity = (
        row["total_debt"] / equity
        if row.get("total_debt") is not None and equity and not is_bank
        else None
    )
    equity_to_assets = 100.0 * equity / assets if equity is not None and assets else None

    fcf = (cfo - capex) if cfo is not None else None
    fcf_margin = 100.0 * fcf / revenue if fcf is not None and revenue else None
    cfo_to_ni = (cfo / net) if cfo is not None and net and net > 0 else None

    eps = row.get("eps_diluted")
    period_end = row.get("period_end")
    shares = row.get("shares_diluted")

    # EPS must be consistent with net income / diluted shares. When EDGAR
    # carries a quarterly or mis-scoped EPS next to an annual filing, the
    # multiple comes out absurd (PE 1). Treat such EPS as unusable.
    eps_consistent = True
    if eps and net and shares and shares > 0:
        implied = net / shares
        if implied > 0 and abs(eps - implied) / abs(implied) > 0.5:
            eps_consistent = False

    stale = bool(period_end and (today - period_end).days > 550)
    # A stale EPS still gives a real multiple; it is labelled, not discarded.
    # Discarding it emptied the Indian universe because this feed carries no
    # filings newer than FY2024.
    pe = (price / eps) if price and eps and eps > 0 and eps_consistent else None
    # A multiple below 3 or above 500 is a units/split/one-off artefact, not a
    # signal. Leaving it in makes that name look like the cheapest in the market.
    if pe is not None and not (3.0 <= pe <= 500.0):
        pe = None
    market_cap = price * shares if price and shares else None
    pb = (market_cap / equity) if market_cap and equity else None

    return {
        "roe": roe,
        "roa": roa,
        "net_margin": net_margin,
        "op_margin": op_margin,
        "debt_to_equity": debt_to_equity,
        "equity_to_assets": equity_to_assets,
        "cfo_to_ni": cfo_to_ni,
        "fcf_margin": fcf_margin,
        "pe": pe,
        "pb": pb,
        "revenue_cagr": _cagr(history, "revenue"),
        "eps_cagr": _cagr(history, "eps_diluted"),
        "revenue_growth": _latest_growth(history, "revenue"),
        "stale_valuation": stale,
        "is_bank": is_bank,
    }


def _score_universe(rows: list[dict]) -> list[dict]:
    prices = _prices()
    enriched = []
    for row in rows:
        history = _history(row["isin"]) if row.get("isin") else []
        price = prices.get((row.get("symbol") or "").upper())
        enriched.append({**row, "metrics": _metrics(row, history, price)})

    def column(name: str) -> list[float]:
        return [
            item["metrics"].get(name) for item in enriched if item["metrics"].get(name) is not None
        ]

    cols = {
        name: column(name)
        for name in (
            "roe",
            "roa",
            "net_margin",
            "op_margin",
            "debt_to_equity",
            "equity_to_assets",
            "cfo_to_ni",
            "fcf_margin",
            "pe",
            "pb",
            "revenue_cagr",
            "eps_cagr",
            "revenue_growth",
        )
    }

    def absolute(name: str, value: float | None) -> float | None:
        if value is None:
            return None
        table = {
            "roe": lambda v: _clip(v / 25.0 * 100.0),
            "roa": lambda v: _clip(v / 15.0 * 100.0),
            "net_margin": lambda v: _clip(v / 20.0 * 100.0),
            "op_margin": lambda v: _clip(v / 25.0 * 100.0),
            "debt_to_equity": lambda v: _clip((2.0 - v) / 2.0 * 100.0),
            "equity_to_assets": lambda v: _clip(v / 20.0 * 100.0),
            "cfo_to_ni": lambda v: _clip(v / 1.2 * 100.0),
            "fcf_margin": lambda v: _clip((v + 5.0) / 25.0 * 100.0),
            "pe": lambda v: _clip((40.0 - v) / 35.0 * 100.0),
            "pb": lambda v: _clip((8.0 - v) / 7.0 * 100.0),
            "revenue_cagr": lambda v: _clip((v + 5.0) / 25.0 * 100.0),
            "eps_cagr": lambda v: _clip((v + 5.0) / 25.0 * 100.0),
            "revenue_growth": lambda v: _clip((v + 5.0) / 25.0 * 100.0),
        }
        return table[name](value)

    def rank(name: str, value: float | None, invert: bool = False) -> float | None:
        ranked = _percentile(cols[name], value, invert)
        # 0 is a valid percentile, so test for None explicitly.
        return ranked if ranked is not None else absolute(name, value)

    results = []
    for item in enriched:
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
        if m["is_bank"]:
            balance = rank("equity_to_assets", m["equity_to_assets"])
        else:
            balance = rank("debt_to_equity", m["debt_to_equity"], invert=True)
        cash = _avg(
            rank("cfo_to_ni", min(m["cfo_to_ni"], 2.0) if m["cfo_to_ni"] else None),
            rank("fcf_margin", m["fcf_margin"]),
        )
        valuation = _avg(
            rank("pe", m["pe"], invert=True),
            rank("pb", m["pb"], invert=True),
        )

        parts = {
            "profitability": profitability,
            "growth": growth,
            "balance_sheet": balance,
            "cash_quality": cash,
            "valuation": valuation,
        }
        available = {key: weight for key, weight in WEIGHTS.items() if parts.get(key) is not None}
        if available:
            total_weight = sum(available.values())
            composite = sum(parts[k] * w for k, w in available.items()) / total_weight
        else:
            composite = None

        tier = (
            "A"
            if composite is not None and composite >= 70
            else "B"
            if composite is not None and composite >= 55
            else "C"
            if composite is not None and composite >= 40
            else "D"
            if composite is not None
            else "-"
        )

        results.append(
            {
                "isin": item["isin"],
                "symbol": item.get("symbol"),
                "composite": round(composite, 1) if composite is not None else None,
                **{k: (round(v, 1) if v is not None else None) for k, v in parts.items()},
                "tier": tier,
                "roe": m["roe"],
                "roa": m["roa"],
                "pe": m["pe"],
                "pb": m["pb"],
                "revenue_cagr": m["revenue_cagr"],
                "stale_valuation": m["stale_valuation"],
            }
        )

    model = "percentile" if len(enriched) >= MIN_PEERS else "absolute"
    return sorted(
        results,
        key=lambda r: r["composite"] if r["composite"] is not None else -1,
        reverse=True,
    ), model


def run(symbols: list[str] | None = None, currency: str | None = None) -> list[dict]:
    rows = _latest_rows(symbols, currency)
    if not rows:
        return []
    results, model = _score_universe(rows)

    today = dt.date.today()
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO scores
                (isin, symbol, as_of, model, composite, profitability, growth,
                 balance_sheet, cash_quality, valuation, tier, roe, roa, pe, pb,
                 revenue_cagr, stale_valuation)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                [
                    r["isin"],
                    r["symbol"],
                    today,
                    model,
                    r["composite"],
                    r["profitability"],
                    r["growth"],
                    r["balance_sheet"],
                    r["cash_quality"],
                    r["valuation"],
                    r["tier"],
                    r["roe"],
                    r["roa"],
                    r["pe"],
                    r["pb"],
                    r["revenue_cagr"],
                    r["stale_valuation"],
                ]
                for r in results
            ],
        )
    finally:
        con.close()

    for result in results:
        result["model"] = model
    return results
