"""Indian annual fundamentals from NSE-filed Ind-AS XBRL.

Why XBRL: it is the filing itself, free, and carries the ISIN — so fundamentals
join directly to a broker tradebook with no ticker mapping.

The instance documents use the BSE/NSE `in-bse-fin` results taxonomy. We read
facts by local element name and pick the **annual consolidated** context. Bank
and NBFC filings use a different taxonomy and are rejected explicitly rather
than silently mis-mapped.

Units are declared in the document (`LevelOfRoundingUsedInFinancialStatements`),
so nothing is assumed about lakh/crore/million.
"""

from __future__ import annotations

import datetime as dt
import time
from collections import defaultdict

import httpx
from lxml import etree
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings
from ..db import init_db

XBRLI = "http://www.xbrl.org/2003/instance"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/json, application/xml, text/xml, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

ROUNDING = {
    "units": 1.0,
    "thousands": 1e3,
    "lakhs": 1e5,
    "lakh": 1e5,
    "millions": 1e6,
    "million": 1e6,
    "crores": 1e7,
    "crore": 1e7,
}

# Money fields are scaled by the declared rounding; per-share and share counts
# are not.
_MONEY_FIELDS = {
    "revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "total_assets",
    "total_liabilities",
    "equity",
    "cash",
    "total_debt",
    "cfo",
    "capex",
}


def _local(element) -> str:
    return etree.QName(element).localname


def _as_float(value) -> float | None:
    """Facts are stored as text; numeric-ness is decided on access."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%b-%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _broadcast(value: str | None) -> dt.date | None:
    if not value:
        return None
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def list_filings(symbol: str, period: str = "Annual") -> list[dict]:
    url = (
        "https://www.nseindia.com/api/corporates-financial-results"
        f"?index=equities&period={period}&symbol={symbol.upper()}"
    )
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise TypeError(f"unexpected NSE response for {symbol}: {payload}")
    return payload


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch_xbrl(url: str) -> bytes:
    with httpx.Client(timeout=90, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(url)
        response.raise_for_status()
        if b"<xbrl" not in response.content[:5000].lower():
            raise RuntimeError(f"not an XBRL document: {url}")
        return response.content


def parse_instance(
    content: bytes,
    known_at: dt.date | None = None,
    financial: bool = False,
) -> dict | None:
    """Extract one annual consolidated row from an Ind-AS results instance.

    `financial` marks banks and NBFCs. For them, finance cost is the cost of the
    product, so it is not added back to pre-tax profit to form an operating line.
    """
    root = etree.fromstring(content)

    facts_by_ctx: dict[str, dict] = defaultdict(dict)
    for element in root.iter():
        context_id = element.get("contextRef")
        if not context_id:
            continue
        text = (element.text or "").strip()
        if element.get("sign") == "-" and text and not text.startswith("-"):
            text = "-" + text
        facts_by_ctx[context_id][_local(element)] = text

    contexts: dict[str, dict] = {}
    for context in root.findall(f".//{{{XBRLI}}}context"):
        context_id = context.get("id")
        start = context.find(f".//{{{XBRLI}}}startDate")
        end = context.find(f".//{{{XBRLI}}}endDate")
        instant = context.find(f".//{{{XBRLI}}}instant")
        dims = sum(
            1 for member in context.iter() if _local(member) in {"explicitMember", "typedMember"}
        )
        contexts[context_id] = {
            "start": start.text if start is not None else None,
            "end": end.text if end is not None else None,
            "instant": instant.text if instant is not None else None,
            "dims": dims,
        }

    # Some archived instances omit the <context> definitions while the facts
    # still reference them. The filing states its own reporting period as
    # facts, so rebuild only what the document itself declares.
    period_hint = None
    for facts in facts_by_ctx.values():
        declared_end = _date(str(facts.get("DateOfEndOfReportingPeriod") or ""))
        if declared_end and (period_hint is None or declared_end > period_hint):
            period_hint = declared_end

    for cid, facts in facts_by_ctx.items():
        if cid in contexts:
            continue
        start = _date(str(facts.get("DateOfStartOfReportingPeriod") or ""))
        end = _date(str(facts.get("DateOfEndOfReportingPeriod") or ""))
        if start and end:
            contexts[cid] = {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "instant": None,
                "dims": 0,
            }
        elif period_hint and facts.get("Assets"):
            contexts[cid] = {
                "start": None,
                "end": None,
                "instant": period_hint.isoformat(),
                "dims": 0,
            }

    # Do not filter on dimension count: older filings hang the consolidated
    # context off a dimension. Requiring the top-line fact is the reliable
    # signal and naturally excludes segment contexts (which use SegmentRevenue).
    def topline(facts: dict) -> float | None:
        """Corporates tag RevenueFromOperations; banks tag InterestEarned/Income."""
        for name in ("RevenueFromOperations", "InterestEarned", "Income"):
            value = _as_float(facts.get(name))
            if value is not None:
                return value
        return None

    durations = [
        cid
        for cid, info in contexts.items()
        if info["start"] and info["end"] and topline(facts_by_ctx[cid]) is not None
    ]
    if not durations:
        return None

    def revenue(cid: str) -> float:
        return topline(facts_by_ctx[cid]) or 0.0

    consolidated = [
        cid
        for cid in durations
        if "consolidated"
        in str(facts_by_ctx[cid].get("NatureOfReportStandaloneConsolidated", "")).lower()
    ]
    candidates = consolidated or durations
    main = max(candidates, key=revenue)
    facts = facts_by_ctx[main]

    instants = [
        cid
        for cid, info in contexts.items()
        if info["instant"] and _as_float(facts_by_ctx[cid].get("Assets")) is not None
    ]
    balance = (
        max(instants, key=lambda cid: _as_float(facts_by_ctx[cid].get("Assets")) or 0)
        if instants
        else None
    )
    bs = facts_by_ctx.get(balance, {}) if balance else {}

    rounding = str(
        facts.get("LevelOfRoundingUsedInFinancialStatements")
        or bs.get("LevelOfRoundingUsedInFinancialStatements")
        or "Units"
    ).lower()
    multiplier = ROUNDING.get(rounding, 1.0)

    period_end = (
        _date(str(facts.get("DateOfEndOfReportingPeriod") or ""))
        or _date(contexts[main]["end"])
        or _date(contexts[balance]["instant"] if balance else "")
    )
    if period_end is None:
        return None

    def money(*names: str) -> float | None:
        for name in names:
            value = _as_float(facts.get(name))
            if value is None:
                value = _as_float(bs.get(name))
            if value is not None:
                return value * multiplier
        return None

    def raw(*names: str) -> float | None:
        for name in names:
            value = _as_float(facts.get(name))
            if value is None:
                value = _as_float(bs.get(name))
            if value is not None:
                return value
        return None

    revenue_value = money("RevenueFromOperations")
    if revenue_value is None:
        interest = money("InterestEarned")
        other = money("OtherIncome")
        if interest is not None:
            revenue_value = interest + (other or 0.0)
        else:
            revenue_value = money("Income")

    pbt = money(
        "ProfitBeforeTax",
        "ProfitLossBeforeTax",
        "ProfitLossFromOrdinaryActivitiesBeforeTax",
    )
    ppop = money("OperatingProfitBeforeProvisionAndContingencies")
    finance_cost = money("FinanceCosts")
    if ppop is not None:
        operating_income = ppop
    elif financial:
        operating_income = None
    elif pbt is not None and finance_cost is not None:
        operating_income = pbt + finance_cost
    else:
        operating_income = pbt

    current_debt = money("BorrowingsCurrent")
    noncurrent_debt = money("BorrowingsNoncurrent")
    if current_debt is not None or noncurrent_debt is not None:
        total_debt = (current_debt or 0.0) + (noncurrent_debt or 0.0)
    else:
        total_debt = money("Borrowings")

    net_income = money(
        "ProfitLossForPeriod",
        "ProfitLossForPeriodFromContinuingOperations",
        "ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",
        "ProfitOrLossAttributableToOwnersOfParent",
    )
    eps = raw(
        "DilutedEarningsLossPerShareFromContinuingOperations",
        "BasicEarningsLossPerShareFromContinuingOperations",
        "DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
    )

    assets = money("Assets", "TotalAssets")
    liabilities = money("Liabilities")
    equity = money("Equity")
    if equity is None:
        # Banks tag share capital and reserves separately.
        capital = money("Capital")
        reserves = money("ReservesAndSurplus")
        if capital is not None or reserves is not None:
            equity = (capital or 0.0) + (reserves or 0.0)
    if equity is None and assets is not None and liabilities is not None:
        equity = assets - liabilities
    if liabilities is None and assets is not None and equity is not None:
        liabilities = assets - equity

    cash = money("CashAndCashEquivalents")
    if cash is None:
        cash = money("CashAndBalancesWithReserveBankOfIndia")

    shares = None
    if net_income and eps:
        shares = net_income / eps

    row = {
        "isin": None,  # filled by the caller from the filing metadata
        "symbol": None,
        "period_end": period_end,
        "fiscal_year": period_end.year,
        "fiscal_period": "FY",
        "form": "XBRL",
        "known_at": known_at or period_end,
        "revenue": revenue_value,
        "gross_profit": None,
        "operating_income": operating_income,
        "net_income": net_income,
        "eps_diluted": eps,
        "total_assets": assets,
        "total_liabilities": liabilities,
        "equity": equity,
        "cash": cash,
        "total_debt": total_debt,
        "cfo": money(
            "CashFlowsFromUsedInOperatingActivities",
            "NetCashFlowsFromUsedInOperatingActivities",
        ),
        "capex": money(
            "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
            "PaymentsToAcquirePropertyPlantAndEquipment",
        ),
        "shares_diluted": shares,
        "currency": "INR",
        "sector": None,
        "source": "nse_xbrl",
        "raw_url": None,
    }
    return row


def _fy_end(filing: dict) -> dt.date | None:
    return _date(str(filing.get("toDate") or "")) or _date(
        str(filing.get("financialYear", "")).split("To")[-1]
    )


def select_usable(filings: list[dict], years: int = 6) -> list[dict]:
    """Annual XBRL filings this parser can read, inside the year window.

    Accepts Ind-AS, Non-Ind-AS and the separate NBFC-IND taxonomy. NBFCs were
    previously dropped because their taxonomy string is not "Ind-AS".
    """
    cutoff_year = dt.date.today().year - years
    usable = []
    for filing in filings:
        if not filing.get("xbrl"):
            continue
        is_bank = str(filing.get("bank")).upper() in {"B", "Y"}
        ind_as = str(filing.get("indAs") or "")
        is_nbfc = ind_as.upper().startswith("NBFC")
        allowed = {"Ind-AS New", "Ind-AS", "Non-Ind-AS", "NBFC-IND"}
        if is_bank:
            allowed |= {"Non-Ind-AS"}
        if ind_as not in allowed and not is_nbfc:
            continue
        fy_end = _fy_end(filing)
        if fy_end is None or fy_end.year < cutoff_year:
            continue
        usable.append({**filing, "_fy_end": fy_end, "_nbfc": is_nbfc})
    return usable


def ingest(symbol: str, years: int = 6) -> dict:
    symbol = symbol.upper()
    filings = list_filings(symbol)
    usable = select_usable(filings, years)

    # Prefer consolidated; fall back to standalone only if nothing else exists.
    consolidated = [f for f in usable if f.get("consolidated") == "Consolidated"]
    chosen_source = "nse_xbrl"
    if not consolidated:
        consolidated = [f for f in usable if f.get("consolidated") == "Non-Consolidated"]
        chosen_source = "nse_xbrl_standalone"
    if not consolidated:
        raise ValueError(f"{symbol}: no Ind-AS annual XBRL filings in range")

    # One row per fiscal year; keep the latest revision.
    consolidated.sort(
        key=lambda f: (f["_fy_end"], _broadcast(f.get("broadCastDate")) or dt.date.min),
        reverse=True,
    )
    latest_by_year: dict[int, dict] = {}
    for filing in consolidated:
        latest_by_year.setdefault(filing["_fy_end"].year, filing)

    rows: list[dict] = []
    errors: list[str] = []

    for year in sorted(latest_by_year, reverse=True):
        filing = latest_by_year[year]
        is_bank = str(filing.get("bank")).upper() in {"B", "Y"}
        try:
            content = fetch_xbrl(filing["xbrl"])
            raw_path = (
                settings.raw_dir
                / "nse"
                / "xbrl"
                / str(filing.get("isin") or symbol)
                / f"{filing['_fy_end']}.xml"
            )
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(content)

            row = parse_instance(
                content,
                known_at=_broadcast(filing.get("broadCastDate")),
                financial=is_bank or bool(filing.get("_nbfc")),
            )
            if not row:
                errors.append(f"{year}: no consolidated context")
                continue
            row["isin"] = filing.get("isin") or f"NSE:{symbol}"
            row["symbol"] = symbol
            row["currency"] = "INR"
            row["sector"] = "bank" if is_bank else ("nbfc" if filing.get("_nbfc") else None)
            row["source"] = chosen_source
            row["raw_url"] = filing["xbrl"]
            if row["revenue"] is None:
                errors.append(f"{year}: revenue missing")
                continue
            rows.append(row)
        except Exception as exc:  # noqa: BLE001 - keep other years
            errors.append(f"{year}: {exc}")
        time.sleep(0.3)

    if not rows:
        raise ValueError(f"{symbol}: parsed 0 rows ({errors[:3]})")

    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO fundamentals
                (isin, symbol, period_end, fiscal_year, fiscal_period, form, known_at,
                 revenue, gross_profit, operating_income, net_income, eps_diluted,
                 total_assets, total_liabilities, equity, cash, total_debt,
                 cfo, capex, shares_diluted, sector, currency, source, raw_url)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                [
                    r["isin"],
                    r["symbol"],
                    r["period_end"],
                    r["fiscal_year"],
                    r["fiscal_period"],
                    r["form"],
                    r["known_at"],
                    r["revenue"],
                    r["gross_profit"],
                    r["operating_income"],
                    r["net_income"],
                    r["eps_diluted"],
                    r["total_assets"],
                    r["total_liabilities"],
                    r["equity"],
                    r["cash"],
                    r["total_debt"],
                    r["cfo"],
                    r["capex"],
                    r["shares_diluted"],
                    r["sector"],
                    r["currency"],
                    r["source"],
                    r["raw_url"],
                ]
                for r in rows
            ],
        )
        con.execute(
            "INSERT INTO data_health (dataset, rows, max_date, status, note) VALUES (?,?,?,?,?)",
            [
                "fundamentals",
                len(rows),
                max(r["period_end"] for r in rows),
                "ok",
                f"NSE {symbol} {chosen_source}",
            ],
        )
    finally:
        con.close()

    return {
        "symbol": symbol,
        "rows": len(rows),
        "isin": rows[0]["isin"],
        "years": sorted(r["fiscal_year"] for r in rows),
        "source": chosen_source,
        "banks": sum(1 for r in rows if r["sector"] == "bank"),
        "errors": errors[:5],
        "filings_seen": len(filings),
    }
