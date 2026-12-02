"""High-risk sleeves: niche (small/mid cap), listed startups, and policy-linked.

These are deliberately separate from the core screen because the failure modes
are different: thin liquidity and wide drawdowns for niche names, no earnings at
all for many startups, and event dependence for policy names.

Nothing here is a forecast. The useful output is the risk profile and a hard
position-size ceiling, not a ranking to chase.
"""

from __future__ import annotations

import math

from ..db import query
from . import screen

# Hard ceilings for anything in these sleeves. High-risk exposure is capped at
# 2% per name and 8% of the portfolio in total.
MAX_SINGLE_WEIGHT = 0.02
MAX_SLEEVE_WEIGHT = 0.08

NICHE_INDICES = ("NIFTY SMALLCAP 250", "NIFTY MIDCAP 150")


def risk_stats(market: str) -> dict[str, dict]:
    """Annualised volatility and one-year max drawdown per symbol."""
    prefix = "US:%" if market.upper() == "US" else "NSE:%"
    frame = query(
        """
        SELECT symbol, trade_date, close
        FROM prices_history
        WHERE isin LIKE ?
        QUALIFY row_number() OVER (
            PARTITION BY symbol ORDER BY trade_date DESC
        ) <= 253
        """,
        [prefix],
    )
    if frame.is_empty():
        return {}
    df = frame.to_pandas()
    out: dict[str, dict] = {}
    for symbol, group in df.groupby("symbol"):
        series = group.sort_values("trade_date")["close"].astype(float)
        series = series.replace(0, float("nan")).dropna()
        if len(series) < 60:
            continue
        returns = series.pct_change().replace([float("inf"), float("-inf")], float("nan")).dropna()
        if returns.empty:
            continue
        vol = float(returns.std() * math.sqrt(252))
        drawdown = float((series / series.cummax() - 1.0).min())
        out[str(symbol).upper()] = {
            "vol_1y": vol if math.isfinite(vol) else None,
            "max_dd_1y": drawdown,
            "close": float(series.iloc[-1]),
        }
    return out


def _score_map(market: str) -> dict[str, dict]:
    return {str(row["symbol"]).upper(): row for row in screen.latest_scores(market)}


def _risk_flags(row: dict) -> list[str]:
    flags = []
    if row.get("composite") is None:
        flags.append("no fundamentals")
    if (row.get("roe") is not None) and row["roe"] < 0:
        flags.append("loss-making")
    if row.get("pe") is None and row.get("composite") is not None:
        flags.append("no positive PE")
    if (row.get("vol_1y") or 0) > 0.35:
        flags.append(f"vol {row['vol_1y'] * 100:.0f}%")
    if (row.get("max_dd_1y") or 0) < -0.35:
        flags.append(f"drawdown {row['max_dd_1y'] * 100:.0f}%")
    return flags


def _build(
    symbols: list[str],
    market: str,
    label: str,
    company: dict[str, str],
    extra: dict[str, dict] | None = None,
) -> list[dict]:
    scores = _score_map(market)
    risk = risk_stats(market)
    policy = screen.policy_hits()
    themes = screen.theme_hits()
    held = screen.held_symbols(market)
    extra = extra or {}

    rows = []
    for symbol in symbols:
        symbol = symbol.upper()
        score = scores.get(symbol, {})
        stats = risk.get(symbol, {})
        policy_row = policy.get(symbol, {})
        theme_row = themes.get(symbol, {})
        row = {
            "symbol": symbol,
            "company": company.get(symbol) or score.get("symbol") or symbol,
            "bucket": label,
            "market": market,
            "composite": score.get("composite"),
            "tier": score.get("tier"),
            "roe": score.get("roe"),
            "pe": score.get("pe"),
            "valuation": score.get("valuation"),
            "policy_events": policy_row.get("events", 0),
            "policy_amount": policy_row.get("amount", 0.0),
            "theme_count": theme_row.get("count", 0),
            "vol_1y": stats.get("vol_1y"),
            "max_dd_1y": stats.get("max_dd_1y"),
            "close": stats.get("close"),
            "held": symbol in held,
            **extra.get(symbol, {}),
        }
        row["flags"] = _risk_flags(row)
        rows.append(row)
    return rows


def _constituents(indices: tuple[str, ...]) -> tuple[list[str], dict[str, str]]:
    frame = query(
        f"""
        SELECT upper(symbol) AS symbol, any_value(company) AS company
        FROM index_constituents
        WHERE upper(index_name) IN ({",".join("?" for _ in indices)})
        GROUP BY upper(symbol)
        """,
        list(indices),
    )
    if frame.is_empty():
        return [], {}
    rows = frame.to_dicts()
    return [row["symbol"] for row in rows], {row["symbol"]: row["company"] for row in rows}


def niche(limit: int = 30) -> list[dict]:
    """Small and mid cap constituents with quality and risk attached."""
    symbols, company = _constituents(NICHE_INDICES)
    if not symbols:
        raise ValueError(
            "no small/mid cap constituents — run "
            '`sm ingest constituents --index "NIFTY SMALLCAP 250"`'
        )
    rows = _build(symbols, "IN", "niche", company)
    # Show the ones with enough data to judge first.
    rows.sort(
        key=lambda r: (
            r["composite"] is None,
            -(r["composite"] or 0),
        )
    )
    return rows[:limit]


def startups(limit: int = 30) -> list[dict]:
    """Listed new-age companies: real numbers on a curated membership list."""
    frame = query(
        "SELECT upper(symbol) AS symbol, any_value(company) AS company FROM listed_startups GROUP BY upper(symbol)"
    )
    if frame.is_empty():
        raise ValueError("no startup list — run `sm import startup-list`")
    symbols = [row["symbol"] for row in frame.to_dicts()]
    company = {row["symbol"]: row["company"] for row in frame.to_dicts()}
    rows = _build(symbols, "IN", "startup", company)
    rows.sort(
        key=lambda r: (
            r["composite"] is None,
            -(r["composite"] or 0),
            r["max_dd_1y"] if r["max_dd_1y"] is not None else 0,
        )
    )
    return rows[:limit]


def policy_linked(market: str = "IN", limit: int = 30, min_events: int = 1) -> list[dict]:
    """Names with disclosed policy, government-award or theme exposure.

    India has no politician trade-disclosure regime, so this is *policy*
    exposure: PLI approvals, government orders, and theme mapping. It is not
    evidence of any politician's ownership.
    """
    market = market.upper()
    if market == "US":
        frame = query(
            """
            SELECT upper(symbol) AS symbol, any_value(name) AS company
            FROM govt_awards WHERE symbol IS NOT NULL
            GROUP BY upper(symbol)
            """
        )
        symbols = [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []
        company = (
            {row["symbol"]: row["company"] for row in frame.to_dicts()}
            if not frame.is_empty()
            else {}
        )
        rows = _build(symbols, "US", "policy", company)
    else:
        frame = query(
            """
            SELECT upper(symbol) AS symbol, count(*) AS events
            FROM policy_events WHERE symbol IS NOT NULL
            GROUP BY upper(symbol)
            HAVING count(*) >= ?
            ORDER BY events DESC
            """,
            [min_events],
        )
        symbols = [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []
        _, company = _constituents(("NIFTY 500",))
        rows = _build(symbols, "IN", "policy", company)

    rows = [row for row in rows if row["policy_events"] >= min_events]
    rows.sort(
        key=lambda r: (
            -(r["policy_amount"] or 0),
            -(r["policy_events"] or 0),
        )
    )
    return rows[:limit]


def congress_flow(days: int = 730, limit: int = 30) -> list[dict]:
    """US tickers by disclosed congressional buying minus selling."""
    frame = query(
        """
        SELECT upper(ticker) AS symbol,
               count(*) FILTER (WHERE lower(side) = 'buy') AS buys,
               count(*) FILTER (WHERE lower(side) = 'sell') AS sells,
               sum(CASE WHEN lower(side) = 'buy'
                        THEN coalesce(amount_high, amount_low, 0)
                        ELSE 0 END) AS bought,
               sum(CASE WHEN lower(side) = 'sell'
                        THEN coalesce(amount_high, amount_low, 0)
                        ELSE 0 END) AS sold
        FROM congress_trades
        WHERE ticker IS NOT NULL
          AND transaction_date >= current_date - to_days(?)
        GROUP BY upper(ticker)
        """,
        [int(days)],
    )
    if frame.is_empty():
        return []
    rows = frame.to_dicts()
    for row in rows:
        row["net"] = (row["bought"] or 0) - (row["sold"] or 0)
        row["bucket"] = "congress"
        row["flags"] = []
        if row["net"] < 0:
            row["flags"].append("net selling")
        row["flags"].append(f"{row['buys']} buy / {row['sells']} sell")
    rows.sort(key=lambda r: r["net"], reverse=True)
    return rows[:limit]
