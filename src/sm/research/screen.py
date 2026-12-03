"""Evidence-based screening for Indian equities, US equities, funds and commodities.

The output is a *triage list*: quality, valuation, growth, balance-sheet and
cash numbers, plus policy/theme context and price position. It is not a return
forecast. Walk-forward validation of both the technical and fundamental rankers
failed, so nothing here should be sized as if it had measured alpha.

Ranking rule (documented, fixed, no tuning):

1. Drop names with no fundamental score (fewer than three of the five pillars,
   or a filing older than three years).
2. Keep names whose PE comes from a filing older than 18 months, flagged `*`;
   the multiple is real but old. A price/EPS mismatch (split or units) is
   flagged `pe_suspect` and carries no valuation rather than a fake cheap one.
3. Sort by quality tier, then by composite, then by valuation (cheaper first).
4. Never boost a name for being cheap alone, or for momentum alone.
"""

from __future__ import annotations

from ..connectors.amfi import is_domestic_equity
from ..db import query

TIER_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3}
# A name needs at least this composite to be a candidate at all.
DEFAULT_MIN_COMPOSITE = 55.0

# Public default examples for the commodity tracker. These are market
# instruments, not user holdings; replace them with your own local universe.
COMMODITY_UNIVERSE = [
    ("GOLDBEES", "IN", "Gold ETF (example)", "gold"),
    ("SILVERBEES", "IN", "Silver ETF (example)", "silver"),
    ("HDFCGOLD", "IN", "Gold ETF (example 2)", "gold"),
    ("SILVERIETF", "IN", "Silver ETF (example 2)", "silver"),
    ("SETFGOLD", "IN", "Gold ETF (example 3)", "gold"),
    ("GLD", "US", "Gold trust (example)", "gold"),
    ("SLV", "US", "Silver trust (example)", "silver"),
    ("DBC", "US", "Broad commodity index (example)", "broad"),
]


def _market_clause(market: str) -> str:
    return "isin LIKE 'CIK:%'" if market.upper() == "US" else "isin NOT LIKE 'CIK:%'"


def latest_scores(market: str) -> list[dict]:
    """Most recent fundamental score per symbol, one row each."""
    frame = query(
        f"""
        SELECT isin, symbol, as_of, model, composite, profitability, growth,
               balance_sheet, cash_quality, valuation, tier, roe, roa, pe, pb,
               revenue_cagr, stale_valuation, pe_suspect
        FROM scores
        WHERE {_market_clause(market)} AND symbol IS NOT NULL
        QUALIFY row_number() OVER (
            PARTITION BY symbol ORDER BY as_of DESC, composite DESC NULLS LAST
        ) = 1
        """
    )
    return frame.to_dicts() if not frame.is_empty() else []


def price_stats(market: str) -> dict[str, dict]:
    """Last close, 200-day mean, 52-week drawdown and one-year return."""
    prefix = "US:%" if market.upper() == "US" else "NSE:%"
    frame = query(
        """
        WITH ranked AS (
            SELECT symbol, close, trade_date,
                   row_number() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
            FROM prices_history
            WHERE isin LIKE ?
        )
        SELECT symbol,
               arg_max(close, trade_date)      AS close,
               max(trade_date)                 AS last_date,
               avg(close) FILTER (WHERE rn <= 200) AS sma200,
               count(*) FILTER (WHERE rn <= 200)   AS n200,
               max(close) FILTER (WHERE rn <= 252) AS high_52w,
               max(close) FILTER (WHERE rn = 252)  AS close_252
        FROM ranked
        GROUP BY symbol
        """,
        [prefix],
    )
    out: dict[str, dict] = {}
    for row in frame.to_dicts():
        close = row["close"]
        sma200 = row["sma200"] if row["n200"] >= 200 else None
        high = row["high_52w"]
        base = row["close_252"]
        out[row["symbol"].upper()] = {
            "close": close,
            "last_date": row["last_date"],
            "sma200": sma200,
            "dist_sma200": (close / sma200 - 1.0) if close and sma200 else None,
            "drawdown_52w": (close / high - 1.0) if close and high else None,
            "ret_1y": (close / base - 1.0) if close and base else None,
        }
    return out


def policy_hits() -> dict[str, dict]:
    frame = query(
        """
        SELECT upper(symbol) AS symbol, count(*) AS events,
               sum(coalesce(amount, 0)) AS amount
        FROM policy_events
        WHERE symbol IS NOT NULL
        GROUP BY upper(symbol)
        """
    )
    return (
        {
            row["symbol"]: {"events": row["events"], "amount": row["amount"]}
            for row in frame.to_dicts()
        }
        if not frame.is_empty()
        else {}
    )


def theme_hits() -> dict[str, dict]:
    frame = query(
        """
        SELECT upper(symbol) AS symbol, count(*) AS n,
               string_agg(theme, ', ') AS themes
        FROM themes
        WHERE symbol IS NOT NULL
        GROUP BY upper(symbol)
        """
    )
    return (
        {row["symbol"]: {"count": row["n"], "themes": row["themes"]} for row in frame.to_dicts()}
        if not frame.is_empty()
        else {}
    )


def insider_flow(days: int = 365) -> dict[str, dict]:
    """Promoter/insider net activity per symbol over the recent window."""
    frame = query(
        """
        SELECT upper(symbol) AS symbol,
               count(*) FILTER (WHERE upper(side) = 'BUY') AS buys,
               count(*) FILTER (WHERE upper(side) = 'SELL') AS sells,
               sum(CASE WHEN upper(side) = 'BUY' THEN coalesce(value, 0) ELSE 0 END) AS bought,
               sum(CASE WHEN upper(side) = 'SELL' THEN coalesce(value, 0) ELSE 0 END) AS sold
        FROM insider_trades
        WHERE symbol IS NOT NULL
          AND trade_date >= current_date - to_days(?)
        GROUP BY upper(symbol)
        """,
        [int(days)],
    )
    if frame.is_empty():
        return {}
    return {row["symbol"]: row for row in frame.to_dicts()}


def held_symbols(market: str) -> set[str]:
    if market.upper() == "US":
        frame = query("SELECT DISTINCT symbol FROM us_positions WHERE quantity > 0")
    else:
        frame = query("SELECT DISTINCT symbol FROM lots WHERE remaining > 1e-9")
    if frame.is_empty():
        return set()
    return {str(row["symbol"]).upper() for row in frame.to_dicts()}


def _industry_map(market: str) -> dict[str, dict]:
    if market.upper() == "US":
        # Prefer the indexed universe; fall back to whatever is held.
        frame = query(
            """
            SELECT upper(symbol) AS symbol, any_value(company) AS company,
                   any_value(industry) AS industry
            FROM index_constituents
            WHERE upper(index_name) = 'S&P 500'
            GROUP BY upper(symbol)
            """
        )
        if frame.is_empty():
            frame = query(
                "SELECT upper(symbol) AS symbol, any_value(name) AS name FROM us_positions GROUP BY upper(symbol)"
            )
            if frame.is_empty():
                return {}
            return {
                row["symbol"]: {"company": row["name"], "industry": None}
                for row in frame.to_dicts()
            }
        return {
            row["symbol"]: {"company": row["company"], "industry": row["industry"]}
            for row in frame.to_dicts()
        }
    frame = query(
        """
        SELECT upper(symbol) AS symbol, company, industry
        FROM index_constituents
        QUALIFY row_number() OVER (PARTITION BY upper(symbol) ORDER BY as_of DESC) = 1
        """
    )
    if frame.is_empty():
        return {}
    return {
        row["symbol"]: {"company": row["company"], "industry": row["industry"]}
        for row in frame.to_dicts()
    }


def _reason(row: dict) -> str:
    bits = []
    if row["roe"] is not None:
        bits.append(f"ROE {row['roe']:.0f}%")
    if row["pe"] is not None:
        bits.append(f"PE {row['pe']:.0f}")
    elif row["pb"] is not None:
        bits.append(f"PB {row['pb']:.1f}")
    if row["revenue_cagr"] is not None:
        bits.append(f"rev CAGR {row['revenue_cagr']:.0f}%")
    if row["valuation"] is not None:
        bits.append(f"valuation pct {row['valuation']:.0f}")
    if row["policy_events"]:
        amount = row["policy_amount"]
        bits.append(
            f"policy {row['policy_events']} events"
            + (f" (₹{amount / 1e7:,.0f} cr)" if amount else "")
        )
    if row["theme_count"]:
        bits.append(f"themes: {row['themes']}")
    if row.get("insider_buys") or row.get("insider_sells"):
        net = row.get("insider_net") or 0.0
        bits.append(
            f"insider {row['insider_buys']}B/{row['insider_sells']}S"
            + (f" (₹{net / 1e7:+,.0f} cr)" if net else "")
        )
    if row["dist_sma200"] is not None:
        bits.append(f"{row['dist_sma200'] * 100:+.0f}% vs 200DMA")
    if row.get("stale_valuation"):
        bits.append("EPS from an older filing")
    if row.get("pe_suspect"):
        bits.append("price and EPS disagree (split or units?) · no valuation")
    return " · ".join(bits)


def select_candidates(
    rows: list[dict],
    min_composite: float = DEFAULT_MIN_COMPOSITE,
    require_above_200dma: bool = False,
    max_pe: float | None = None,
    include_held: bool = True,
) -> list[dict]:
    """Filter and order enriched rows. Pure function, unit-tested."""
    kept = []
    for row in rows:
        composite = row.get("composite")
        if composite is None or composite < min_composite:
            continue
        if row.get("stale_valuation"):
            # Keep the name: the multiple is real but derived from an old
            # filing. It is flagged in the output instead of being dropped.
            row["stale_valuation"] = True
        if require_above_200dma:
            distance = row.get("dist_sma200")
            if distance is None or distance <= 0:
                continue
        if max_pe is not None:
            pe = row.get("pe")
            if pe is None or pe > max_pe:
                continue
        if not include_held and row.get("held"):
            continue
        kept.append(row)

    kept.sort(
        key=lambda r: (
            TIER_ORDER.get(r.get("tier"), 9),
            -(r.get("composite") or 0),
            -(r.get("valuation") if r.get("valuation") is not None else -1),
        )
    )
    return kept


def equities(
    market: str = "IN",
    min_composite: float = DEFAULT_MIN_COMPOSITE,
    limit: int = 25,
    require_above_200dma: bool = False,
    include_held: bool = True,
    max_pe: float | None = None,
) -> list[dict]:
    """Ranked candidate list with the evidence behind every rank."""
    market = market.upper()
    scores = latest_scores(market)
    if not scores:
        raise ValueError(
            f"no {market} fundamental scores — run `sm score` after ingesting fundamentals"
        )

    prices = price_stats(market)
    policy = policy_hits()
    themes = theme_hits()
    insider = insider_flow() if market == "IN" else {}
    held = held_symbols(market)
    meta = _industry_map(market)

    rows = []
    for item in scores:
        symbol = str(item["symbol"]).upper()
        price = prices.get(symbol, {})
        info = meta.get(symbol, {})
        policy_row = policy.get(symbol, {})
        theme_row = themes.get(symbol, {})
        insider_row = insider.get(symbol, {})

        row = {
            "symbol": symbol,
            "company": info.get("company") or symbol,
            "industry": info.get("industry"),
            "market": market,
            "as_of": item["as_of"],
            "composite": item["composite"],
            "tier": item["tier"],
            "profitability": item["profitability"],
            "growth": item["growth"],
            "balance_sheet": item["balance_sheet"],
            "cash_quality": item["cash_quality"],
            "valuation": item["valuation"],
            "roe": item["roe"],
            "pe": item["pe"],
            "pb": item["pb"],
            "revenue_cagr": item["revenue_cagr"],
            "stale_valuation": item["stale_valuation"],
            "pe_suspect": bool(item.get("pe_suspect")),
            "close": price.get("close"),
            "dist_sma200": price.get("dist_sma200"),
            "drawdown_52w": price.get("drawdown_52w"),
            "ret_1y": price.get("ret_1y"),
            "policy_events": policy_row.get("events", 0),
            "policy_amount": policy_row.get("amount", 0.0),
            "theme_count": theme_row.get("count", 0),
            "themes": theme_row.get("themes"),
            "insider_buys": int(insider_row.get("buys") or 0),
            "insider_sells": int(insider_row.get("sells") or 0),
            "insider_net": float(insider_row.get("bought") or 0)
            - float(insider_row.get("sold") or 0),
            "held": symbol in held,
        }
        row["reason"] = _reason(row)
        rows.append(row)

    return select_candidates(
        rows,
        min_composite=min_composite,
        require_above_200dma=require_above_200dma,
        max_pe=max_pe,
        include_held=include_held,
    )[:limit]


def funds(limit: int = 20, category: str | None = None) -> list[dict]:
    """Fund shortlist: quality score, size held, and duplication."""
    frame = query(
        """
        WITH names AS (
            SELECT scheme_code, any_value(scheme_name) AS nav_name,
                   any_value(category) AS category
            FROM mf_nav GROUP BY scheme_code
        ),
        pos AS (
            SELECT scheme_code, any_value(scheme_name) AS held_name,
                   sum(units) AS units, avg(avg_cost) AS avg_cost
            FROM mf_positions GROUP BY scheme_code
        )
        SELECT s.scheme_code,
               coalesce(pos.held_name, names.nav_name, s.scheme_code) AS scheme_name,
               names.category,
               pos.units, pos.avg_cost,
               s.cagr_1y, s.cagr_3y, s.vol, s.max_dd, s.sharpe,
               s.downside_capture, s.score, s.as_of
        FROM fund_scores s
        LEFT JOIN pos USING (scheme_code)
        LEFT JOIN names USING (scheme_code)
        QUALIFY row_number() OVER (
            PARTITION BY s.scheme_code ORDER BY s.as_of DESC
        ) = 1
        """
    )
    if frame.is_empty():
        return []

    from ..portfolio import overlap  # local import avoids a cycle

    overlaps = overlap.build()["pairs"]
    dup: dict[str, list[str]] = {}
    for pair in overlaps:
        if pair["overlap"] >= 0.8:
            dup.setdefault(pair["left"], []).append(pair["right_name"])
            dup.setdefault(pair["right"], []).append(pair["left_name"])

    rows = []
    for row in frame.to_dicts():
        if not is_domestic_equity(row["scheme_name"]):
            # Gold and overseas funds are not comparable with a Nifty 50 benchmark.
            continue
        notes = []
        if row["units"]:
            notes.append(f"held {row['units']:,.1f} units")
        else:
            notes.append("not held")
        if row["scheme_code"] in dup:
            notes.append("duplicate of " + ", ".join(dup[row["scheme_code"]]))
        if row["sharpe"] is None:
            notes.append("low-volatility fund; Sharpe not meaningful")
        rows.append(
            {
                **row,
                "held": bool(row["units"]),
                "duplicate": row["scheme_code"] in dup,
                "note": "; ".join(notes),
            }
        )

    rows.sort(key=lambda r: r["score"] or 0, reverse=True)
    if category:
        needle = category.lower()
        rows = [
            row
            for row in rows
            if needle
            in ((row.get("category") or "") + " " + (row.get("scheme_name") or "")).lower()
        ]
    return rows[:limit]


def commodities() -> list[dict]:
    """Commodity trackers with price position and current holdings."""
    rows = []
    for symbol, market, name, kind in COMMODITY_UNIVERSE:
        stats = price_stats(market).get(symbol.upper())
        if stats is None:
            rows.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "kind": kind,
                    "market": market,
                    "close": None,
                    "dist_sma200": None,
                    "ret_1y": None,
                    "held": False,
                    "note": "no price history — run `sm ingest prices --symbol "
                    f"{symbol} --market {market}`",
                }
            )
            continue
        held = symbol.upper() in held_symbols(market)
        rows.append(
            {
                "symbol": symbol,
                "name": name,
                "kind": kind,
                "market": market,
                **stats,
                "held": held,
                "note": "held" if held else "",
            }
        )
    return rows


def coverage() -> dict:
    """How much of each universe actually has fundamentals and prices."""
    out = {}
    for market, prefix in (("IN", "NSE:%"), ("US", "US:%")):
        constituents = query(f"SELECT count(*) AS n FROM prices_history WHERE isin LIKE '{prefix}'")
        priced = query(
            f"SELECT count(DISTINCT symbol) AS n FROM prices_history WHERE isin LIKE '{prefix}'"
        )
        scored = query(
            f"SELECT count(DISTINCT symbol) AS n FROM scores WHERE {_market_clause(market)}"
        )
        universe = query(
            "SELECT count(*) AS n FROM index_constituents WHERE index_name = 'NIFTY 500'"
        )
        out[market] = {
            "priced_symbols": priced.to_dicts()[0]["n"],
            "scored_symbols": scored.to_dicts()[0]["n"],
            "price_rows": constituents.to_dicts()[0]["n"],
            "nifty500_constituents": universe.to_dicts()[0]["n"],
        }
    return out
