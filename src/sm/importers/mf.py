"""Mutual fund holdings import.

Generic CSV, fuzzy-matched to AMFI's scheme universe (already in `mf_nav`).
Works with exports from Zerodha Coin, Kuvera, MFCentral, or a hand-built sheet.

Columns (aliases accepted):
  scheme_name/scheme/fund, units/qty, avg_cost/average_cost, scheme_code, buy_date
"""

from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

from ..db import init_db

# Words that carry no identity. "Flexi cap" vs "liquid" must decide the match.
_STOP = {
    "mutual",
    "fund",
    "funds",
    "scheme",
    "plan",
    "option",
    "growth",
    "direct",
    "regular",
    "the",
    "of",
    "and",
}


def _tokens(name: str) -> frozenset[str]:
    return frozenset(
        token for token in re.findall(r"[a-z0-9]+", name.lower()) if token not in _STOP
    )


def _attrs(name: str) -> tuple[str, str]:
    low = name.lower()
    plan = "direct" if "direct" in low else "regular" if "regular" in low else ""
    if "idcw" in low or "dividend" in low or "payout" in low:
        option = "idcw"
    elif "growth" in low:
        option = "growth"
    else:
        option = ""
    return plan, option


_ALIASES = {
    "scheme_name": ("scheme_name", "scheme", "fund", "fund_name", "instrument", "name"),
    "scheme_code": ("scheme_code", "code", "amfi_code"),
    "units": ("units", "qty", "quantity", "unit_balance", "balance"),
    "avg_cost": ("avg_cost", "average_cost", "avg_nav", "cost", "nav"),
    "buy_date": ("buy_date", "date", "purchase_date", "transaction_date"),
}


def _norm(header: str) -> str:
    return (
        header.strip()
        .lower()
        .replace("\ufeff", "")
        .replace(" ", "_")
        .replace(".", "")
        .replace("-", "_")
    )


def catalogue(con) -> list[dict]:
    """Every scheme at its own latest NAV, pre-tokenised.

    NAV dates are staggered by scheme, so a global max date silently drops most
    of the universe.
    """
    rows = con.execute(
        """
        SELECT scheme_code, scheme_name
        FROM mf_nav
        QUALIFY row_number() OVER (PARTITION BY scheme_code ORDER BY nav_date DESC) = 1
        """
    ).fetchall()
    result = []
    for code, name in rows:
        if not name:
            continue
        plan, option = _attrs(name)
        result.append(
            {
                "code": code,
                "name": name,
                "tokens": _tokens(name),
                "plan": plan,
                "option": option,
            }
        )
    return result


def match_scheme(
    name: str,
    cat: list[dict],
    cutoff: float = 0.55,
    min_margin: float = 0.05,
) -> tuple[dict | None, float, float]:
    """Jaccard on identity tokens, with plan/option as hard filters.

    Returns (match, score, margin). A near-tie is rejected: wrong-fund matches
    are worse than no match.
    """
    target = _tokens(name)
    tplan, toption = _attrs(name)

    def score(candidate: dict) -> float:
        union = target | candidate["tokens"]
        return len(target & candidate["tokens"]) / len(union) if union else 0.0

    filtered = cat
    if tplan:
        # Never cross Direct/Regular: that silently changes the expense ratio.
        filtered = [c for c in filtered if not c["plan"] or c["plan"] == tplan]
    if toption:
        filtered = [c for c in filtered if not c["option"] or c["option"] == toption]

    scored = sorted(((score(c), c) for c in filtered), key=lambda pair: pair[0], reverse=True)
    if not scored:
        return None, 0.0, 0.0
    best_score, best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    margin = best_score - second
    if best_score < cutoff or margin < min_margin:
        return None, best_score, margin
    return best, best_score, margin


def _read(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        mapping = {}
        for raw in reader.fieldnames or []:
            key = _norm(raw)
            for canonical, aliases in _ALIASES.items():
                if key in aliases:
                    mapping[raw] = canonical
                    break
        rows = []
        for raw_row in reader:
            row = {mapping[k]: (v or "").strip() for k, v in raw_row.items() if k in mapping}
            if row.get("scheme_name") or row.get("scheme_code"):
                rows.append(row)
        return rows


def _number(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.replace(",", "").replace("₹", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def suggestions(name: str, cat: list[dict], k: int = 3) -> list[dict]:
    """Closest candidates, for when a name cannot be matched confidently."""
    target = _tokens(name)
    tplan, toption = _attrs(name)
    filtered = [
        c
        for c in cat
        if (not tplan or not c["plan"] or c["plan"] == tplan)
        and (not toption or not c["option"] or c["option"] == toption)
    ]
    scored = sorted(
        (
            (len(target & c["tokens"]) / len(target | c["tokens"]), c)
            for c in filtered
            if target | c["tokens"]
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )
    return [
        {"code": c["code"], "name": c["name"], "score": round(score, 2)} for score, c in scored[:k]
    ]


def import_holdings(path: str | Path, account: str = "mf", cutoff: float = 0.55) -> dict:
    path = Path(path)
    rows = _read(path)
    if not rows:
        raise ValueError(f"{path.name}: no holdings rows recognised")

    con = init_db()
    try:
        cat = catalogue(con)
        if not cat:
            raise ValueError("mf_nav is empty — run `sm ingest mf-nav` first")

        records, unmatched, low_confidence = [], [], []
        by_code = {c["code"]: c for c in cat}

        for row in rows:
            units = _number(row.get("units"))
            cost = _number(row.get("avg_cost"))
            if not units or units <= 0 or cost is None:
                unmatched.append({"row": row.get("scheme_name"), "reason": "bad units/cost"})
                continue

            code = (row.get("scheme_code") or "").strip()
            if code and code in by_code:
                match, score = by_code[code], 1.0
            else:
                match, score, _margin = match_scheme(row.get("scheme_name") or "", cat, cutoff)
                if not match:
                    reason = "ambiguous" if score else "no match"
                    unmatched.append(
                        {
                            "row": row.get("scheme_name"),
                            "reason": f"{reason} ({score:.2f})",
                            "suggestions": suggestions(row.get("scheme_name") or "", cat),
                        }
                    )
                    continue
                if score < 0.8:
                    low_confidence.append(
                        {
                            "row": row.get("scheme_name"),
                            "matched": match["name"],
                            "score": round(score, 2),
                        }
                    )

            records.append(
                [
                    account,
                    match["code"],
                    match["name"],
                    units,
                    cost,
                    _date(row.get("buy_date")),
                    path.name,
                ]
            )

        # A holdings file is a snapshot, not a delta.
        con.execute("DELETE FROM mf_positions WHERE account = ?", [account])

        if records:
            con.executemany(
                """
                INSERT OR REPLACE INTO mf_positions
                    (account, scheme_code, scheme_name, units, avg_cost, buy_date, source)
                VALUES (?,?,?,?,?,?,?)
                """,
                records,
            )
    finally:
        con.close()

    return {
        "file": path.name,
        "matched": len(records),
        "unmatched": unmatched[:20],
        "unmatched_count": len(unmatched),
        "low_confidence": low_confidence[:20],
    }


def valuation(account: str | None = None) -> list[dict]:
    con = init_db()
    try:
        sql = """
            WITH latest_nav AS (
              SELECT scheme_code, nav, nav_date
              FROM mf_nav
              QUALIFY row_number() OVER (PARTITION BY scheme_code ORDER BY nav_date DESC) = 1
            )
            SELECT p.scheme_code, p.scheme_name, p.units, p.avg_cost, p.buy_date,
                   n.nav, n.nav_date
            FROM mf_positions p
            LEFT JOIN latest_nav n ON n.scheme_code = p.scheme_code
            WHERE p.units > 0
        """
        params: list = []
        if account:
            sql += " AND p.account = ?"
            params.append(account)
        rows = con.execute(sql + " ORDER BY p.scheme_name", params).fetchall()
    finally:
        con.close()

    result = []
    for code, name, units, cost, buy_date, nav, nav_date in rows:
        invested = units * cost
        value = units * nav if nav is not None else invested
        pnl = value - invested
        result.append(
            {
                "scheme_code": code,
                "scheme_name": name,
                "units": units,
                "avg_cost": cost,
                "nav": nav,
                "invested": invested,
                "value": value,
                "pnl": pnl,
                "pnl_pct": (pnl / invested * 100) if invested else None,
                "buy_date": buy_date,
                "nav_date": nav_date,
            }
        )
    return result
