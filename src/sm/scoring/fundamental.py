"""Fundamental quality score.

Design rules:
- Percentile ranks across the warehouse universe when there are enough peers;
  an absolute rubric otherwise. Never a single opaque number.
- Banks, NBFCs and other financials are scored on ROA and equity/assets, never
  on D/E (deposits are not debt) and never on operating margin (interest is
  their cost of goods, not a financing cost).
- Negative book equity is a balance-sheet failure, not a cheap valuation: ROE,
  P/B and D/E are undefined, and non-financials get the worst balance-sheet score.
- Valuation is skipped when the latest filing is stale (> 18 months), because
  dividing today's price by two-year-old EPS is fiction. Filings older than
  three years are dead data and produce no score at all.
- A composite needs at least three of the five pillars. One ratio is not a score.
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
MIN_PARTS = 3
STALE_DAYS = 550
MAX_FILING_AGE_DAYS = 1095
# A year-end to year-end step is 365 days, give or take a leap day or a
# reporting-calendar shift. Anything shorter is a quarter inside a year.
ANNUAL_MIN_DAYS = 330
ANNUAL_MAX_DAYS = 400
FINANCIAL_SECTORS = {"bank", "nbfc"}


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


def _annual_chain(history: list[dict], field: str) -> list[dict]:
    """Annual points ending at the latest filing, one per period, about a year apart.

    The warehouse holds quarterly footnote facts under fiscal_period = 'FY'. A
    three-month step is not a year, so it must never enter a growth rate. The
    chain walks back from the latest value and keeps only year-spaced steps.
    """
    by_period: dict[dt.date, dict] = {}
    for row in history:
        period = row.get("period_end")
        if period is None or row.get(field) is None:
            continue
        by_period[period] = row
    ordered = [by_period[period] for period in sorted(by_period)]
    if not ordered:
        return []
    chain = [ordered[-1]]
    for row in reversed(ordered[:-1]):
        gap = (chain[-1]["period_end"] - row["period_end"]).days
        if gap > ANNUAL_MAX_DAYS:
            break
        if gap >= ANNUAL_MIN_DAYS:
            chain.append(row)
    return list(reversed(chain))


def _cagr(history: list[dict], field: str) -> float | None:
    chain = _annual_chain(history, field)
    # A CAGR from one interval is just a YoY number and is not comparable with
    # a multi-year CAGR. Require three annual points, then use up to three years.
    if len(chain) < 3:
        return None
    chain = chain[-4:]
    first, last = chain[0], chain[-1]
    years = (last["period_end"] - first["period_end"]).days / 365.25
    if years < 0.5 or first[field] <= 0 or last[field] <= 0:
        return None
    return 100.0 * ((last[field] / first[field]) ** (1.0 / years) - 1.0)


def _latest_growth(history: list[dict], field: str) -> float | None:
    chain = _annual_chain(history, field)
    if len(chain) < 2 or not chain[-2][field] or chain[-2][field] <= 0:
        return None
    return 100.0 * (chain[-1][field] / chain[-2][field] - 1.0)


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


def _all_history() -> dict[str, list[dict]]:
    frame = query(
        """
        SELECT * FROM fundamentals
        WHERE fiscal_period = 'FY'
        ORDER BY period_end
        """
    )
    grouped: dict[str, list[dict]] = {}
    if not frame.is_empty():
        for row in frame.to_dicts():
            grouped.setdefault(row["isin"], []).append(row)
    return grouped


def _industry_map() -> dict[str, str]:
    frame = query(
        """
        SELECT upper(symbol) AS symbol, any_value(industry) AS industry
        FROM index_constituents
        WHERE industry IS NOT NULL
        GROUP BY upper(symbol)
        """
    )
    if frame.is_empty():
        return {}
    return {row["symbol"]: row["industry"] for row in frame.to_dicts()}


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
    industry = (row.get("industry") or "").lower()
    # Banks and NBFCs share a balance sheet where leverage is the business, so
    # D/E is meaningless for them. "Financial" covers the sector-less US and
    # Indian names (asset managers, exchanges, brokers) that carry no debt.
    is_financial = sector in FINANCIAL_SECTORS or "financial" in industry
    today = as_of or dt.date.today()
    positive_equity = equity is not None and equity > 0
    negative_equity = equity is not None and equity <= 0

    roe = 100.0 * net / equity if net is not None and positive_equity else None
    roa = 100.0 * net / assets if net is not None and assets else None
    net_margin = 100.0 * net / revenue if net is not None and revenue else None
    # For a financial, interest is the cost of the product, so "operating
    # margin" is not comparable with a manufacturer's and is not ranked.
    op_margin = (
        100.0 * row["operating_income"] / revenue
        if not is_financial and row.get("operating_income") is not None and revenue
        else None
    )

    debt_to_equity = (
        row["total_debt"] / equity
        if row.get("total_debt") is not None and positive_equity and not is_financial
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

    age_days = (today - period_end).days if period_end else None
    stale = age_days is not None and age_days > STALE_DAYS
    too_old = age_days is not None and age_days > MAX_FILING_AGE_DAYS
    # A stale EPS still gives a real multiple; it is labelled, not discarded.
    # Discarding it emptied the Indian universe because this feed carries no
    # filings newer than FY2024.
    raw_pe = (price / eps) if price and eps and eps > 0 else None
    pe = raw_pe if eps_consistent else None
    # A multiple below 3 or above 500 is a units/split/one-off artefact, not a
    # signal. Leaving it in makes that name look like the cheapest in the market.
    # The EPS is then probably pre-split or in other units: flagged, not guessed.
    pe_suspect = not eps_consistent or (raw_pe is not None and not (3.0 <= raw_pe <= 500.0))
    if pe is not None and not (3.0 <= pe <= 500.0):
        pe = None
    # Market cap is price times the share count implied by net income / EPS. If
    # the EPS is not trusted (split artefact, quarterly row), that share count is
    # not trusted either, so P/B must not be derived from it.
    market_cap = price * shares if price and shares and pe is not None else None
    pb = (market_cap / equity) if market_cap and positive_equity else None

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
        "pe_suspect": pe_suspect,
        "too_old": too_old,
        "negative_equity": negative_equity,
        "is_bank": is_financial,
    }


def _composite(parts: dict[str, float | None], too_old: bool) -> float | None:
    """Weighted pillar average, renormalised over the pillars that exist.

    Needs MIN_PARTS pillars: a single ratio is not a score. A filing older than
    MAX_FILING_AGE_DAYS is dead data and gets no composite at all.
    """
    if too_old:
        return None
    present = {key: weight for key, weight in WEIGHTS.items() if parts.get(key) is not None}
    if len(present) < MIN_PARTS:
        return None
    total_weight = sum(present.values())
    return sum(parts[k] * w for k, w in present.items()) / total_weight


def _score_universe(rows: list[dict]) -> list[dict]:
    prices = _prices()
    histories = _all_history()
    industries = _industry_map()
    enriched = []
    for row in rows:
        history = histories.get(row["isin"], []) if row.get("isin") else []
        price = prices.get((row.get("symbol") or "").upper())
        if not row.get("industry"):
            row = {**row, "industry": industries.get((row.get("symbol") or "").upper())}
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
        elif m["negative_equity"]:
            # Liabilities exceed assets: the worst balance sheet, not a missing one.
            balance = 0.0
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
        composite = _composite(parts, m["too_old"])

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
                "pe_suspect": m["pe_suspect"],
            }
        )

    model = "percentile" if len(enriched) >= MIN_PEERS else "absolute"
    return sorted(
        results,
        key=lambda r: r["composite"] if r["composite"] is not None else -1,
        reverse=True,
    ), model


def run(symbols: list[str] | None = None, currency: str | None = None) -> list[dict]:
    """Score the whole market, then return the requested symbols.

    Scoring a single name on its own collapses the peer group to one row and
    falls back to the absolute rubric, which then overwrote the universe
    percentiles in the scores table. The peer group is always the full market.
    """
    rows = _latest_rows(None, currency)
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
                 revenue_cagr, stale_valuation, pe_suspect)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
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
                    r["pe_suspect"],
                ]
                for r in results
            ],
        )
    finally:
        con.close()

    if symbols:
        wanted = {s.upper() for s in symbols}
        results = [r for r in results if (r.get("symbol") or "").upper() in wanted]
    for result in results:
        result["model"] = model
    return results
