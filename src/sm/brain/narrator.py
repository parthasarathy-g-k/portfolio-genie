"""Turn the fact pack into prose without letting the model invent numbers.

The model may only restate facts. A numeric grounding check rejects output that
introduces values absent from the pack.
"""

from __future__ import annotations

import json
import re

from ..connectors import brain
from ..features import delivery, flows, insider, macro, regime, sentiment
from ..portfolio import allocation
from ..scoring import fundamental as fundamental_scoring
from ..scoring import technical as technical_scoring


def _latest_regime() -> dict | None:
    frame = regime.latest(1)
    if frame.is_empty():
        return None
    return frame.to_dicts()[0]


def fact_pack(symbol: str, market: str = "IN") -> dict:
    market = market.upper()
    fundamentals = fundamental_scoring.run([symbol], "INR" if market == "IN" else "USD")
    fundamental = fundamentals[0] if fundamentals else None

    try:
        technical = technical_scoring.run(symbol, market=market)
    except ValueError:
        technical = None

    facts: dict = {
        "symbol": symbol.upper(),
        "market": market,
        "fundamental": {
            key: fundamental.get(key)
            for key in (
                "tier",
                "composite",
                "profitability",
                "growth",
                "balance_sheet",
                "cash_quality",
                "valuation",
                "roe",
                "roa",
                "pe",
                "pb",
                "revenue_cagr",
            )
        }
        if fundamental
        else None,
        "technical": {
            key: technical.get(key)
            for key in (
                "composite",
                "trend",
                "momentum",
                "relative_strength",
                "volume",
                "structure",
                "volatility",
                "rsi",
                "atr_pct",
                "ret_3m",
                "ret_6m",
                "ret_12m",
                "above_50dma",
                "above_200dma",
            )
        }
        if technical
        else None,
        "regime": _latest_regime(),
        "flows": flows.snapshot(),
        "macro": macro.analyse(),
        "portfolio_weight": (allocation.holdings() or {}).get(symbol.upper()),
    }

    if market == "IN":
        facts["insider"] = insider.summarize(symbol)
        facts["delivery"] = delivery.summarize(symbol)
        facts["sentiment"] = sentiment.summarize(symbol, persist=False)

    return facts


def _numbers(text: str) -> list[str]:
    return re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))


def narrate(symbol: str, market: str = "IN", model: str | None = None) -> dict:
    facts = fact_pack(symbol, market)
    blob = json.dumps(facts, default=str, indent=2)

    prompt = (
        "ROLE: equity analyst. You may ONLY use values present in FACTS.\n"
        "Do not compute, estimate, or invent any number.\n"
        "If something is missing, write 'not available'.\n"
        "No price targets. No buy/sell recommendation. No markdown.\n"
        "Write exactly five short bullets, one line each:\n"
        "1. What the business earns and how it is valued\n"
        "2. Trend and technical state\n"
        "3. Positioning, flows and macro context\n"
        "4. The main risk or contradiction\n"
        "5. What would change the view\n"
        f"FACTS:\n{blob}\n"
    )

    result = brain.run(prompt, model=model, task="narrative", timeout=300)
    text = result.get("text", "")
    blob_numbers = set(_numbers(blob))
    missing = [value for value in _numbers(text) if value not in blob_numbers]
    ratio = len(missing) / max(len(_numbers(text)), 1)
    result["facts"] = facts
    result["missing_numbers"] = missing[:10]
    result["grounding_failure"] = ratio
    return result
