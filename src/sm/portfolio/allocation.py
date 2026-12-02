"""Risk-based allocation.

No alpha assumption. Weights come from inverse volatility, then hard caps, then
a regime-based deployment scalar. Every number here is arithmetic on observed
prices, not a prediction.

Tax-aware trims use FIFO lots, preferring long-term holdings.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..db import query

REGIME_DEPLOY = {
    "risk_on": 1.00,
    "neutral": 0.80,
    "risk_off": 0.55,
    "crisis": 0.30,
    "unknown": 0.75,
}

CESS = 0.04
LTCG_RATE = 0.125 * (1 + CESS)  # 13.0% including cess
STCG_RATE = 0.20 * (1 + CESS)  # 20.8% including cess
LTCG_EXEMPTION = 125_000.0
LONG_TERM_DAYS = 365


def estimate_tax(
    gain: float, long_term: bool, exemption_left: float = 0.0
) -> tuple[float, float, float]:
    """Return (tax, taxable_gain, exemption_used). Losses pay no tax."""
    if gain <= 0:
        return 0.0, 0.0, 0.0
    if not long_term:
        return gain * STCG_RATE, gain, 0.0
    used = min(gain, max(exemption_left, 0.0))
    taxable = max(gain - used, 0.0)
    return taxable * LTCG_RATE, taxable, used


@dataclass(frozen=True)
class Constraints:
    single_cap: float = 0.08
    sector_cap: float = 0.25
    cash_floor: float = 0.05
    min_weight: float = 0.005
    max_positions: int = 20


def universe(index: str = "NIFTY 50") -> list[dict]:
    frame = query(
        "SELECT symbol, company, industry FROM index_constituents WHERE index_name = ?",
        [index.upper()],
    )
    return frame.to_dicts() if not frame.is_empty() else []


def price_matrix(symbols: list[str], lookback: int = 252) -> pd.DataFrame | None:
    frame = query(
        """
        SELECT symbol, trade_date, close
        FROM prices_history
        WHERE isin LIKE 'NSE:%'
        ORDER BY trade_date
        """
    )
    if frame.is_empty():
        return None
    df = frame.to_pandas()
    df = df[df["symbol"].isin(symbols)]
    if df.empty:
        return None
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    pivot = df.pivot_table(index="trade_date", columns="symbol", values="close", aggfunc="last")
    # Restrict to the comparison window first: mixing a 5-year series with
    # 2-year ETFs otherwise makes the coverage threshold drop every ETF.
    pivot = pivot.tail(lookback + 1)
    pivot = pivot.dropna(axis=1, thresh=int(0.6 * len(pivot)))
    if pivot.empty:
        return None
    pivot = pivot.ffill().dropna()

    # Drop series with an unadjusted split or a bad print: a >50% one-day move
    # in an index/ETF is almost always a data defect, not a return.
    returns = pivot.pct_change()
    bad = [column for column in pivot.columns if (returns[column].abs() > 0.5).any()]
    if bad:
        pivot = pivot.drop(columns=bad)
    return pivot if not pivot.empty else None


def volatility(pivot: pd.DataFrame) -> tuple[dict[str, float], pd.DataFrame]:
    returns = pivot.pct_change().dropna()
    annual = returns.std() * math.sqrt(252.0)
    return {symbol: float(value) for symbol, value in annual.items() if value > 0}, returns


def inverse_vol_weights(vols: dict[str, float]) -> dict[str, float]:
    inverse = {symbol: 1.0 / vol for symbol, vol in vols.items() if vol > 0}
    total = sum(inverse.values())
    return {symbol: value / total for symbol, value in inverse.items()} if total else {}


def erc_weights(returns: pd.DataFrame) -> dict[str, float]:
    """Equal risk contribution via multiplicative fixed point.

    Each asset contributes the same share of portfolio variance, so correlated
    clusters receive less capital than they would under inverse volatility.
    """
    symbols = list(returns.columns)
    if len(symbols) < 2:
        return {}

    covariance = returns.cov().to_numpy() * 252.0
    covariance += np.eye(len(symbols)) * 1e-10  # ridge for near-singular cases
    inverse = 1.0 / np.sqrt(np.diag(covariance))
    weights = inverse / inverse.sum()

    for _ in range(2000):
        marginal = covariance @ weights
        contribution = weights * marginal
        if np.any(contribution <= 0):
            break
        target = contribution.mean()
        updated = weights * np.sqrt(target / contribution)
        updated /= updated.sum()
        if np.max(np.abs(updated - weights)) < 1e-10:
            weights = updated
            break
        weights = updated

    return {symbol: float(weight) for symbol, weight in zip(symbols, weights)}


def apply_constraints(
    weights: dict[str, float],
    sectors: dict[str, str],
    constraints: Constraints,
    deploy: float,
) -> dict[str, float]:
    if not weights:
        return {}

    # Cannot deploy more than the actual position count times the single cap.
    positions = min(constraints.max_positions, len(weights))
    deploy = min(deploy, positions * constraints.single_cap)

    def enforce(items: dict[str, float]) -> dict[str, float]:
        for _ in range(50):
            before = dict(items)
            items = cap_single(items, constraints.single_cap)
            items = cap_sector(items, sectors, constraints.sector_cap)
            if max(abs(items[s] - before[s]) for s in items) < 1e-9:
                break
        return items

    weights = enforce(dict(weights))
    total = sum(weights.values())
    if total <= 0:
        return {}

    # Scale to the deployment target, prune, then re-enforce caps on the final
    # set. Pruning changes the denominator and can otherwise breach a cap.
    weights = {s: v / total * deploy for s, v in weights.items()}
    weights = {s: v for s, v in weights.items() if v >= constraints.min_weight}
    ranked = sorted(weights.items(), key=lambda item: item[1], reverse=True)
    weights = dict(ranked[: constraints.max_positions])
    total = sum(weights.values())
    if total <= 0:
        return {}
    weights = {s: v / total * deploy for s, v in weights.items()}
    return enforce(weights)


def cap_single(weights: dict[str, float], cap: float) -> dict[str, float]:
    result = dict(weights)
    for _ in range(100):
        excess = 0.0
        capped: set[str] = set()
        for symbol, weight in result.items():
            if weight > cap + 1e-12:
                excess += weight - cap
                result[symbol] = cap
                capped.add(symbol)
        if excess <= 1e-12:
            break
        free = [symbol for symbol in result if symbol not in capped]
        total = sum(result[symbol] for symbol in free)
        if total <= 1e-12:
            break
        for symbol in free:
            result[symbol] += excess * result[symbol] / total
    return result


def cap_sector(weights: dict[str, float], sectors: dict[str, str], cap: float) -> dict[str, float]:
    result = dict(weights)
    for _ in range(100):
        totals: dict[str, float] = defaultdict(float)
        for symbol, weight in result.items():
            totals[sectors.get(symbol, "Unknown")] += weight
        excess = 0.0
        frozen: set[str] = set()
        for sector, total in totals.items():
            if total > cap + 1e-12:
                scale = cap / total
                excess += total - cap
                for symbol in result:
                    if sectors.get(symbol, "Unknown") == sector:
                        result[symbol] *= scale
                        frozen.add(symbol)
        if excess <= 1e-12:
            break
        free = [symbol for symbol in result if symbol not in frozen]
        total = sum(result[symbol] for symbol in free)
        if total <= 1e-12:
            break
        for symbol in free:
            result[symbol] += excess * result[symbol] / total
    return result


def target_weights(
    vols: dict[str, float],
    sectors: dict[str, str],
    constraints: Constraints,
    deploy: float,
) -> dict[str, float]:
    """Inverse-vol base weights with caps. Kept for callers and tests."""
    return apply_constraints(inverse_vol_weights(vols), sectors, constraints, deploy)


def risk_metrics(weights: dict[str, float], returns: pd.DataFrame, deploy: float) -> dict:
    common = [symbol for symbol in weights if symbol in returns.columns]
    if not common:
        return {}
    series = pd.Series({symbol: weights[symbol] for symbol in common})
    portfolio = (returns[common] * series).sum(axis=1)
    vol = float(portfolio.std() * math.sqrt(252.0))
    curve = (1.0 + portfolio).cumprod()
    drawdown = float((curve / curve.cummax() - 1.0).min())
    # Concentration must be measured on invested weights, not cash-diluted ones.
    invested = sum(weights.values())
    normalized = sorted((w / invested for w in weights.values()), reverse=True) if invested else []
    hhi = sum(w * w for w in normalized)
    return {
        "vol": vol,
        "max_drawdown": drawdown,
        "hhi": hhi,
        "effective_n": (1.0 / hhi) if hhi else None,
        "top5": sum(normalized[:5]),
        "deploy": deploy,
    }


def holdings() -> dict[str, float] | None:
    frame = query(
        """
        WITH latest AS (
          SELECT symbol, close FROM prices_daily
          WHERE trade_date = (SELECT max(trade_date) FROM prices_daily)
        )
        SELECT l.symbol,
               sum(l.remaining * coalesce(x.close, l.price)) AS value
        FROM lots l
        LEFT JOIN latest x ON x.symbol = l.symbol
        WHERE l.remaining > 1e-9
        GROUP BY l.symbol
        """
    )
    if frame.is_empty():
        return None
    rows = frame.to_dicts()
    total = sum(row["value"] or 0 for row in rows)
    if total <= 0:
        return None
    return {row["symbol"].upper(): (row["value"] or 0) / total for row in rows}


def holdings_invested() -> float | None:
    frame = query("SELECT sum(remaining * price) AS invested FROM lots WHERE remaining > 1e-9")
    if frame.is_empty():
        return None
    value = frame.to_dicts()[0].get("invested")
    return float(value) if value else None


def holdings_total() -> float | None:
    frame = query(
        """
        WITH latest AS (
          SELECT symbol, close FROM prices_daily
          WHERE trade_date = (SELECT max(trade_date) FROM prices_daily)
        )
        SELECT sum(l.remaining * coalesce(x.close, l.price)) AS value
        FROM lots l
        LEFT JOIN latest x ON x.symbol = l.symbol
        WHERE l.remaining > 1e-9
        """
    )
    if frame.is_empty():
        return None
    value = frame.to_dicts()[0].get("value")
    return float(value) if value else None


def trim_plan(
    symbol: str,
    value_to_sell: float,
    price: float,
    ltcg_used: float = 0.0,
) -> list[dict] | None:
    frame = query(
        """
        SELECT lot_id, buy_date, remaining, price, term
        FROM lots
        WHERE upper(symbol) = ? AND remaining > 1e-9
        ORDER BY buy_date
        """,
        [symbol.upper()],
    )
    if price <= 0:
        latest = query(
            """
            SELECT close FROM prices_daily
            WHERE upper(symbol) = ?
            ORDER BY trade_date DESC
            LIMIT 1
            """,
            [symbol.upper()],
        )
        if not latest.is_empty():
            price = float(latest.to_dicts()[0]["close"] or 0.0)

    if frame.is_empty() or price <= 0:
        return None

    lots = frame.to_dicts()
    today = dt.date.today()

    def is_long_term(lot: dict) -> bool:
        if lot.get("term") == "LONG":
            return True
        if lot.get("term") == "SHORT":
            return False
        if not lot["buy_date"]:
            return False
        return (today - lot["buy_date"]).days >= LONG_TERM_DAYS

    # Long-term lots first: lower tax, and they are the ones worth harvesting.
    lots.sort(key=lambda lot: (0 if is_long_term(lot) else 1, lot["buy_date"] or today))

    remaining_value = value_to_sell
    exemption_left = max(0.0, LTCG_EXEMPTION - ltcg_used)
    plan = []
    for lot in lots:
        if remaining_value <= 1e-9:
            break
        sell_qty = min(lot["remaining"], remaining_value / price)
        if sell_qty <= 0:
            continue
        gain = (price - lot["price"]) * sell_qty
        long_term = is_long_term(lot)
        rate = LTCG_RATE if long_term else STCG_RATE
        tax, taxable, used = estimate_tax(gain, long_term, exemption_left)
        exemption_left = max(0.0, exemption_left - used)
        plan.append(
            {
                "lot_id": lot["lot_id"],
                "buy_date": lot["buy_date"],
                "quantity": sell_qty,
                "buy_price": lot["price"],
                "holding_days": (today - lot["buy_date"]).days if lot["buy_date"] else None,
                "term": "LONG" if long_term else "SHORT",
                "est_gain": gain,
                "taxable_gain": taxable,
                "exemption_used": used,
                "est_tax": tax,
                "tax_rate": rate,
            }
        )
        remaining_value -= sell_qty * price
    return plan


def build(
    index: str = "NIFTY 50",
    constraints: Constraints | None = None,
    lookback: int = 252,
    symbols: list[str] | None = None,
    method: str = "erc",
    universe_mode: str = "index",
) -> dict:
    constraints = constraints or Constraints()
    current_holdings = holdings() or {}

    members = universe(index)
    if not members:
        raise ValueError(f"no constituents for {index} — run `sm ingest regime`")

    if universe_mode == "current" and current_holdings:
        lookup = {m["symbol"].upper(): m for m in members}
        members = [
            {
                "symbol": symbol,
                "company": lookup.get(symbol, {}).get("company", symbol),
                "industry": lookup.get(symbol, {}).get("industry", f"Held:{symbol}"),
            }
            for symbol in current_holdings
        ]
    elif symbols:
        wanted = {s.upper() for s in symbols}
        members = [m for m in members if m["symbol"].upper() in wanted]
    sectors = {m["symbol"].upper(): m.get("industry") or "Unknown" for m in members}
    names = {m["symbol"].upper(): m.get("company") or m["symbol"] for m in members}

    if universe_mode == "index" and not symbols:
        # Held ETFs and non-index names stay eligible instead of being forced
        # to a 0% target.
        for symbol in current_holdings:
            if symbol not in sectors:
                # Each non-index holding gets its own sector key so the sector
                # cap does not lump unrelated ETFs together.
                sectors[symbol] = f"Held:{symbol}"
                names[symbol] = symbol

    pivot = price_matrix(list(sectors), lookback)
    if pivot is None:
        raise ValueError("price history missing — run `sm ingest regime`")

    vols, returns = volatility(pivot)
    vols = {s: v for s, v in vols.items() if s in sectors}
    if len(vols) < 5:
        raise ValueError("need at least 5 symbols with price history")

    regime_rows = query(
        "SELECT state, score FROM regime_daily ORDER BY trade_date DESC LIMIT 1"
    ).to_dicts()
    state = regime_rows[0]["state"] if regime_rows else "unknown"
    scalar = REGIME_DEPLOY.get(state, REGIME_DEPLOY["unknown"])
    deploy = max(0.0, min(1.0, (1.0 - constraints.cash_floor) * scalar))

    if method == "erc":
        columns = [symbol for symbol in sectors if symbol in returns.columns]
        base = erc_weights(returns[columns]) if len(columns) >= 2 else {}
        if not base:
            base = inverse_vol_weights(vols)
    else:
        base = inverse_vol_weights(vols)

    weights = apply_constraints(base, sectors, constraints, deploy)
    # Caps can bind below the policy deployment; report the actual invested sum.
    deploy = sum(weights.values())
    metrics = risk_metrics(weights, returns, deploy)
    current = current_holdings or None
    excluded = (
        sorted(symbol for symbol in current_holdings if symbol not in vols)
        if current_holdings
        else []
    )
    prices = {
        symbol: float(pivot[symbol].iloc[-1]) for symbol in weights if symbol in pivot.columns
    }

    return {
        "index": index.upper(),
        "method": method,
        "universe_mode": universe_mode,
        "regime": state,
        "deploy": deploy,
        "cash": 1.0 - deploy,
        "weights": weights,
        "sectors": sectors,
        "names": names,
        "vols": vols,
        "metrics": metrics,
        "prices": prices,
        "current": current,
        "excluded": excluded,
        "constraints": constraints,
    }
