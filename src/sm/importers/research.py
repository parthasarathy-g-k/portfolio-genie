"""Import research CSV (Perplexity/manual) for policy, themes, startups and macro.

One file, one `kind` column:
  policy  : country,symbol,isin,scheme,event_type,amount,event_date,note,source_url
  theme   : theme,symbol,exposure,rationale,source
  startup : company,country,sector,round,amount,deal_date,investors,source_url
  smart_money : country,symbol,holder,holder_type,event_type,amount,event_date,note,source_url
  macro   : dimension,country,series,event_date,event_type,value,unit,stance,symbol,theme,note,source_url
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

import pandas as pd

from ..db import init_db

MACRO_DIMENSIONS = {
    "rates",
    "bonds",
    "flows",
    "china",
    "policymaker",
    "tech",
    "crypto",
    "commodities",
    "climate",
}


def _date(value) -> dt.date | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (dt.date, dt.datetime)):
        return value.date() if isinstance(value, dt.datetime) else value
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%b %Y", "%Y"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def _number(value) -> float | None:
    try:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return None
        return float(str(value).replace(",", "").replace("₹", "").replace("$", ""))
    except (TypeError, ValueError):
        return None


def _text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


_UNIT_ALIASES = {
    "percent": "pct",
    "%": "pct",
    "inr_crore": "inr_cr",
    "inr_cr": "inr_cr",
    "inr_lakh_crore": "inr_lakh_cr",
    "inr_trillion": "inr_trn",
    "usd_billion": "usd_bn",
    "usd_million": "usd_mn",
    "usd_trillion": "usd_trn",
}


def _unit(value) -> str:
    text = _text(value).lower()
    return _UNIT_ALIASES.get(text, text)


def _symbol(value) -> str:
    """Normalise ticker lists: 'NA' → empty, commas/spaces → ';' separators."""
    text = _text(value).upper()
    if text in {"", "NA", "N/A", "NONE", "-"}:
        return ""
    parts = [part.strip() for part in text.replace(",", ";").split(";")]
    return ";".join(part for part in parts if part)


def _macro_event(row) -> list | None:
    """Map one research row to `macro_events`. Returns None if unusable."""
    dimension = _text(row.get("dimension")).lower()
    if not dimension:
        kind = _text(row.get("kind")).lower()
        if kind in MACRO_DIMENSIONS:
            dimension = kind
    if dimension not in MACRO_DIMENSIONS:
        return None

    event_date = _date(row.get("event_date"))
    if event_date is None:
        return None

    country = _text(row.get("country")).upper() or "GLOBAL"
    series = _text(row.get("series")) or dimension
    event_type = _text(row.get("event_type")).lower() or "level"
    value = _number(row.get("value"))
    symbol = _symbol(row.get("symbol"))
    theme = _text(row.get("theme"))
    seed = f"{country}|{dimension}|{series}|{event_type}|{event_date}|{value}|{symbol}|{theme}"
    return [
        "ME:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
        dimension,
        country,
        series,
        event_date,
        event_type,
        value,
        _unit(row.get("unit")),
        _text(row.get("stance")).lower() or "NA",
        symbol,
        theme,
        _text(row.get("note")),
        _text(row.get("source_url")),
    ]


def import_file(path: str | Path, replace: bool = False) -> dict:
    path = Path(path)
    frame = pd.read_csv(path)
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    if "kind" not in frame.columns:
        raise ValueError("research CSV needs a 'kind' column")

    policy, themes, startups, smart_money, macro = [], [], [], [], []
    seen_policy: set[tuple] = set()
    duplicates = 0
    for _, row in frame.iterrows():
        kind = _text(row.get("kind")).lower()
        if kind == "policy":
            country = _text(row.get("country")).upper() or "IN"
            symbol = _text(row.get("symbol")).upper()
            scheme = _text(row.get("scheme"))
            event_type = _text(row.get("event_type")) or "incentive"
            event_date = _date(row.get("event_date"))
            if not symbol or not scheme or event_date is None:
                continue
            # The same order is often reported under several scheme labels.
            # Collapse on symbol + date + amount when an amount exists.
            amount = _number(row.get("amount"))
            key = (
                (symbol, event_date, round(amount, 2))
                if amount is not None
                else (symbol, event_date, scheme, event_type)
            )
            if key in seen_policy:
                duplicates += 1
                continue
            seen_policy.add(key)
            seed = f"{country}|{symbol}|{scheme}|{event_type}|{event_date}"
            policy.append(
                [
                    "PE:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                    country,
                    symbol,
                    _text(row.get("isin")),
                    scheme,
                    event_type,
                    amount,
                    _text(row.get("currency")) or ("INR" if country == "IN" else "USD"),
                    event_date,
                    _text(row.get("note")),
                    _text(row.get("source_url")),
                ]
            )
        elif kind == "theme":
            theme = _text(row.get("theme"))
            symbol = _text(row.get("symbol")).upper()
            exposure = _number(row.get("exposure"))
            if not theme or not symbol or exposure is None:
                continue
            themes.append(
                [
                    theme,
                    symbol,
                    max(0.0, min(1.0, exposure)),
                    _text(row.get("rationale")),
                    _text(row.get("source")),
                ]
            )
        elif kind == "smart_money":
            country = _text(row.get("country")).upper() or "IN"
            symbol = _text(row.get("symbol")).upper()
            holder = _text(row.get("holder"))
            event_type = _text(row.get("event_type")) or "shareholding"
            event_date = _date(row.get("event_date"))
            if not symbol or not holder or event_date is None:
                continue
            seed = f"{country}|{symbol}|{holder}|{event_type}|{event_date}"
            smart_money.append(
                [
                    "SM:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                    country,
                    symbol,
                    holder,
                    _text(row.get("holder_type")),
                    event_type,
                    _number(row.get("amount")),
                    _text(row.get("currency")) or ("INR" if country == "IN" else "USD"),
                    event_date,
                    _text(row.get("note")),
                    _text(row.get("source_url")),
                ]
            )
        elif kind == "startup":
            company = _text(row.get("company"))
            if not company:
                continue
            deal_country = _text(row.get("country")).upper() or "IN"
            deal_date = _date(row.get("deal_date"))
            seed = f"{company}|{_text(row.get('round'))}|{deal_date}"
            startups.append(
                [
                    "SD:" + hashlib.sha1(seed.encode()).hexdigest()[:20],
                    company,
                    deal_country,
                    _text(row.get("sector")),
                    _text(row.get("round")),
                    _number(row.get("amount")),
                    _text(row.get("currency")) or ("INR" if deal_country == "IN" else "USD"),
                    deal_date,
                    _text(row.get("investors")),
                    _text(row.get("source_url")),
                ]
            )
        elif kind == "macro" or kind in MACRO_DIMENSIONS:
            event = _macro_event(row)
            if event is not None:
                macro.append(event)

    if not (policy or themes or startups or smart_money or macro):
        raise ValueError(f"{path.name}: no rows recognised")

    con = init_db()
    try:
        if replace:
            if policy:
                con.execute("DELETE FROM policy_events")
            if themes:
                con.execute("DELETE FROM themes")
            if startups:
                con.execute("DELETE FROM startup_deals")
            if smart_money:
                con.execute("DELETE FROM smart_money_events")
            if macro:
                con.execute("DELETE FROM macro_events")
        if policy:
            con.executemany(
                """
                INSERT OR REPLACE INTO policy_events
                    (event_id, country, symbol, isin, scheme, event_type, amount,
                     currency, event_date, note, source_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                policy,
            )
        if themes:
            con.executemany(
                """
                INSERT OR REPLACE INTO themes
                    (theme, symbol, exposure, rationale, source)
                VALUES (?,?,?,?,?)
                """,
                themes,
            )
        if startups:
            con.executemany(
                """
                INSERT OR REPLACE INTO startup_deals
                    (deal_id, company, country, sector, round, amount, currency,
                     deal_date, investors, source_url)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                startups,
            )
        if smart_money:
            con.executemany(
                """
                INSERT OR REPLACE INTO smart_money_events
                    (event_id, country, symbol, holder, holder_type, event_type,
                     amount, currency, event_date, note, source_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                smart_money,
            )
        if macro:
            con.executemany(
                """
                INSERT OR REPLACE INTO macro_events
                    (event_id, dimension, country, series, event_date, event_type,
                     value, unit, stance, symbol, theme, note, source_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                macro,
            )
    finally:
        con.close()

    return {
        "file": path.name,
        "policy": len(policy),
        "themes": len(themes),
        "startups": len(startups),
        "smart_money": len(smart_money),
        "macro": len(macro),
        "duplicates": duplicates,
    }
