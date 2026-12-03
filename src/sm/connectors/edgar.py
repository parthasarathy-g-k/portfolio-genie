"""SEC EDGAR company facts ingestion (US fundamentals).

Free, authoritative, no API key. SEC asks for a descriptive User-Agent with a
contact address; set SM_SEC_UA to something real before relying on it.

Point-in-time: each fact carries `filed`, which becomes `known_at`. We keep the
latest filed value per period; a full revision history is a later addition.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from collections import defaultdict

import httpx
import polars as pl
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_FUNDAMENTAL_SCHEMA = {
    "isin": pl.String,
    "symbol": pl.String,
    "period_end": pl.Date,
    "fiscal_year": pl.Int64,
    "fiscal_period": pl.String,
    "form": pl.String,
    "known_at": pl.Date,
    "revenue": pl.Float64,
    "gross_profit": pl.Float64,
    "operating_income": pl.Float64,
    "net_income": pl.Float64,
    "eps_diluted": pl.Float64,
    "total_assets": pl.Float64,
    "total_liabilities": pl.Float64,
    "equity": pl.Float64,
    "cash": pl.Float64,
    "total_debt": pl.Float64,
    "cfo": pl.Float64,
    "capex": pl.Float64,
    "shares_diluted": pl.Float64,
    "currency": pl.String,
    "source": pl.String,
    "raw_url": pl.String,
}

CONCEPT_MAP: dict[str, list[str]] = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities"],
    "equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "total_debt": ["LongTermDebt", "DebtLongtermAndShorttermCombinedAmount"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "shares_diluted": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}

UNITS = {
    "eps_diluted": "USD/shares",
    "shares_diluted": "shares",
}
_DEFAULT_UNIT = "USD"
_ACCEPTED_FORMS = {"10-K", "10-Q", "20-F"}
_ACCEPTED_PERIODS = {"FY", "Q1", "Q2", "Q3", "Q4"}

# Many issuers report debt as components, not a single total.
_DEBT_COMPONENTS = (
    "LongTermDebtCurrent",
    "LongTermDebtNoncurrent",
    "CommercialPaper",
    "OtherShortTermBorrowings",
)


def normalise_cik(value: str | int) -> int:
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        raise ValueError(f"invalid CIK: {value!r}")
    return int(digits)


def _user_agent() -> str:
    # SEC rejects User-Agents that look like placeholders or contain prose.
    # Override with SM_SEC_UA (ideally "name email@domain") for best behaviour.
    return os.environ.get("SM_SEC_UA", "sm-personal-research/0.1 (personal research)")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch(cik: str | int) -> dict:
    cik_int = normalise_cik(cik)
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_int:010d}.json"
    with httpx.Client(
        timeout=60,
        follow_redirects=True,
        headers={"User-Agent": _user_agent(), "Accept": "application/json"},
    ) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.json()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def resolve_cik(symbol: str) -> int:
    """Ticker -> CIK via SEC's public mapping."""
    url = "https://www.sec.gov/files/company_tickers.json"
    with httpx.Client(
        timeout=60, follow_redirects=True, headers={"User-Agent": _user_agent()}
    ) as client:
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
    wanted = symbol.strip().upper()
    for item in payload.values():
        if str(item.get("ticker", "")).upper() == wanted:
            return int(item["cik_str"])
    raise ValueError(f"SEC has no CIK for ticker {symbol!r}")


def _duration_matches(entry: dict, fiscal_period: str) -> bool:
    """True when a duration fact spans the period its label claims.

    10-Ks carry quarterly footnote tables tagged fp = FY. Those facts span about
    90 days, so they are quarters, not years. Instant facts (balance sheet,
    share counts) have no start date and always pass.
    """
    start_raw, end_raw = entry.get("start"), entry.get("end")
    if not start_raw or not end_raw:
        return True
    try:
        days = (dt.date.fromisoformat(end_raw) - dt.date.fromisoformat(start_raw)).days
    except ValueError:
        return False
    low, high = (330, 400) if fiscal_period == "FY" else (75, 105)
    return low <= days <= high


def parse_companyfacts(payload: dict, years: int = 8) -> list[dict]:
    cik = normalise_cik(payload.get("cik", 0))
    isin = f"CIK:{cik:010d}"
    facts = (payload.get("facts") or {}).get("us-gaap") or {}
    cutoff = dt.date.today() - dt.timedelta(days=365 * years)

    collected: list[tuple[str, tuple[dt.date, str], dict, dt.date]] = []
    for field, concepts in CONCEPT_MAP.items():
        unit = UNITS.get(field, _DEFAULT_UNIT)
        for concept in concepts:
            node = facts.get(concept)
            if not node:
                continue
            for entry in (node.get("units") or {}).get(unit) or []:
                if entry.get("form") not in _ACCEPTED_FORMS:
                    continue
                fiscal_period = entry.get("fp")
                if fiscal_period not in _ACCEPTED_PERIODS:
                    continue
                if not _duration_matches(entry, fiscal_period):
                    continue
                end_raw, filed_raw = entry.get("end"), entry.get("filed")
                if not end_raw or not filed_raw:
                    continue
                try:
                    period_end = dt.date.fromisoformat(end_raw)
                    filed = dt.date.fromisoformat(filed_raw)
                except ValueError:
                    continue
                if period_end < cutoff:
                    continue
                collected.append((field, (period_end, fiscal_period), entry, filed))

    # Point-in-time: the first filing that reported a period is when the market
    # learned it. Later 10-Ks only repeat comparatives; they must not move
    # known_at forward or overwrite the original values.
    first_filed: dict[tuple[dt.date, str], dt.date] = {}
    for _, key, _, filed in collected:
        first_filed[key] = min(first_filed.get(key, filed), filed)

    periods: dict[tuple[dt.date, str], dict] = {}
    for field, key, entry, filed in collected:
        if filed != first_filed[key]:
            continue
        period_end, fiscal_period = key
        row = periods.setdefault(
            key,
            {
                "isin": isin,
                "period_end": period_end,
                "fiscal_year": entry.get("fy"),
                "fiscal_period": fiscal_period,
                "form": entry.get("form"),
                "known_at": filed,
                "revenue": None,
                "gross_profit": None,
                "operating_income": None,
                "net_income": None,
                "eps_diluted": None,
                "total_assets": None,
                "total_liabilities": None,
                "equity": None,
                "cash": None,
                "total_debt": None,
                "cfo": None,
                "capex": None,
                "shares_diluted": None,
                "currency": "USD",
                "source": "sec_edgar",
                "raw_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
            },
        )
        if row[field] is None:
            row[field] = entry.get("val")

    # Fill total_debt from components when no single total was tagged.
    component_sum: dict[tuple, float] = defaultdict(float)
    for concept in _DEBT_COMPONENTS:
        node = facts.get(concept)
        if not node:
            continue
        # Use the original filing only, matching the main pass. A later 10-K
        # repeats prior-year comparatives; counting them doubles the debt.
        earliest: dict[tuple, dict] = {}
        for entry in (node.get("units") or {}).get("USD", []):
            if entry.get("form") not in _ACCEPTED_FORMS:
                continue
            if entry.get("fp") not in _ACCEPTED_PERIODS:
                continue
            if not _duration_matches(entry, entry["fp"]):
                continue
            end_raw, filed_raw = entry.get("end"), entry.get("filed")
            if not end_raw or not filed_raw:
                continue
            try:
                period_end = dt.date.fromisoformat(end_raw)
                filed = dt.date.fromisoformat(filed_raw)
            except ValueError:
                continue
            if period_end < cutoff:
                continue
            key = (period_end, entry["fp"])
            if key not in earliest or filed < earliest[key]["_filed"]:
                earliest[key] = {**entry, "_filed": filed}

        for key, entry in earliest.items():
            if key in periods and periods[key]["total_debt"] is None:
                component_sum[key] += entry.get("val") or 0.0

    for key, value in component_sum.items():
        if value > 0:
            periods[key]["total_debt"] = value

    return sorted(periods.values(), key=lambda r: r["period_end"])


def ingest(
    cik: str | int | None = None,
    years: int = 8,
    symbol: str | None = None,
) -> dict:
    if cik is None:
        if not symbol:
            raise ValueError("pass a CIK or a ticker symbol")
        cik = resolve_cik(symbol)

    payload = fetch(cik)
    rows = parse_companyfacts(payload, years)
    if not rows:
        raise ValueError(f"no usable facts for CIK {cik}")

    if symbol:
        for row in rows:
            row["symbol"] = symbol.upper()

    con = init_db()
    try:
        frame = pl.DataFrame(rows, schema_overrides=_FUNDAMENTAL_SCHEMA)
        con.register("incoming_fundamentals", frame)
        con.execute(
            """
            INSERT OR REPLACE INTO fundamentals
                (isin, symbol, period_end, fiscal_year, fiscal_period, form, known_at,
                 revenue, gross_profit, operating_income, net_income, eps_diluted,
                 total_assets, total_liabilities, equity, cash, total_debt,
                 cfo, capex, shares_diluted, currency, source, raw_url)
            SELECT isin, symbol, period_end, fiscal_year, fiscal_period, form, known_at,
                   revenue, gross_profit, operating_income, net_income, eps_diluted,
                   total_assets, total_liabilities, equity, cash, total_debt,
                   cfo, capex, shares_diluted, currency, source, raw_url
            FROM incoming_fundamentals
            """
        )
        if symbol:
            con.execute(
                "UPDATE fundamentals SET symbol = ? WHERE isin = ?",
                [symbol.upper(), rows[0]["isin"]],
            )
        con.execute(
            "INSERT INTO data_health (dataset, rows, max_date, status, note) VALUES (?,?,?,?,?)",
            ["fundamentals", len(rows), max(r["period_end"] for r in rows), "ok", f"CIK {cik}"],
        )
    finally:
        con.close()

    return {
        "cik": normalise_cik(cik),
        "rows": len(rows),
        "isin": rows[0]["isin"],
        "symbol": symbol.upper() if symbol else None,
    }
