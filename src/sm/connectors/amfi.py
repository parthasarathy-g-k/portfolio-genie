"""AMFI daily NAV ingestion.

Source: https://www.amfiindia.com/spages/NAVAll.txt (official, free, one file/day).
Format: SchemeCode;ISIN-Growth;ISIN-Reinvest;Scheme Name;NAV;Date
"""

from __future__ import annotations

import datetime as dt

import httpx
import polars as pl
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings
from ..db import init_db

_URLS = (
    "https://www.amfiindia.com/spages/NAVAll.txt",
    "https://portal.amfiindia.com/spages/NAVAll.txt",
)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) sm/0.1",
    "Accept": "text/plain,*/*",
}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def download() -> str:
    last: Exception | None = None
    with httpx.Client(timeout=90, follow_redirects=True, headers=_HEADERS) as client:
        for url in _URLS:
            try:
                response = client.get(url)
                response.raise_for_status()
                text = response.text
                if "Scheme Code" in text and len(text) > 100_000:
                    return text
                last = RuntimeError(f"unexpected payload from {url} ({len(text)} bytes)")
            except Exception as exc:  # noqa: BLE001 - fall through to next mirror
                last = exc
    raise RuntimeError(f"AMFI download failed: {last}")


def parse(text: str) -> pl.DataFrame:
    """Parse both legacy (6-field) and current (8-field) NAVAll layouts.

    Current header:
      Scheme Code;ISIN Growth;ISIN Reinvest;Scheme Name;Plan;Option;NAV;Date
    So locate the date from the right, then the nearest numeric field before it.
    """
    rows: list[dict] = []
    for line in text.splitlines():
        parts = [part.strip().lstrip("\ufeff") for part in line.split(";")]
        if len(parts) < 6:
            continue
        code = parts[0]
        if not code.isdigit():
            continue

        date_at = None
        for i in range(len(parts) - 1, 2, -1):
            try:
                nav_date = dt.datetime.strptime(parts[i], "%d-%b-%Y").date()
                date_at = i
                break
            except ValueError:
                continue
        if date_at is None:
            continue

        nav = None
        for i in range(date_at - 1, 2, -1):
            raw = parts[i].replace(",", "")
            if not raw or raw.upper() in {"N.A.", "NA", "-"}:
                continue
            try:
                nav = float(raw)
                break
            except ValueError:
                continue
        if nav is None:
            continue

        name = parts[3]
        # Plan/Option live between name and NAV in the 8-field layout.
        if date_at >= 7:
            extras = [parts[4], parts[5]]
            suffix = " - ".join(x for x in extras if x)
            if suffix:
                name = f"{name} - {suffix}"

        rows.append(
            {
                "scheme_code": code,
                "nav_date": nav_date,
                "nav": nav,
                "isin_growth": parts[1] or None,
                "isin_reinvest": parts[2] or None,
                "scheme_name": name,
            }
        )
    if not rows:
        raise ValueError("AMFI payload contained no parsable NAV rows")
    return pl.DataFrame(rows).with_columns(
        pl.col("nav_date").cast(pl.Date),
        pl.col("nav").cast(pl.Float64),
    )


def ingest() -> dict:
    text = download()
    today = dt.date.today()
    raw_path = settings.raw_dir / "amfi" / f"navall_{today:%Y-%m-%d}.txt"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(text, encoding="utf-8")

    frame = parse(text)
    max_date = frame.select(pl.col("nav_date").max()).item()

    con = init_db()
    try:
        con.register("incoming", frame)
        # Idempotent: a scheme-date either matches an existing row or is new.
        con.execute(
            """
            INSERT OR REPLACE INTO mf_nav
                (scheme_code, nav_date, nav, isin_growth, isin_reinvest, scheme_name, source)
            SELECT scheme_code, nav_date, nav, isin_growth, isin_reinvest,
                   scheme_name, 'amfi'
            FROM incoming
            """
        )
        con.execute(
            "INSERT INTO data_health (dataset, rows, max_date, status, note) VALUES (?,?,?,?,?)",
            ["mf_nav", frame.height, max_date, "ok", raw_path.name],
        )
    finally:
        con.close()

    return {"rows": frame.height, "max_date": str(max_date), "raw": str(raw_path)}


EQUITY_KEYWORDS = (
    "flexi cap",
    "large cap",
    "mid cap",
    "small cap",
    "multi cap",
    "multicap",
    "large & mid",
    "value",
    "focused",
    "elss",
    "index",
    "nifty",
    "sensex",
    "sectoral",
    "thematic",
    "dividend yield",
    "contra",
    "equity",
)

DEBT_KEYWORDS = (
    "liquid",
    "overnight",
    "gilt",
    "debt",
    "bond",
    "money market",
    "ultra short",
    "low duration",
    "short duration",
    "medium duration",
    "long duration",
    "credit risk",
    "banking & psu",
    "corporate",
    "dynamic",
    "floating",
    "interval",
    "fixed maturity",
)


# Gold, silver, commodity and overseas schemes match the equity keywords (for
# example "Gold Value" or "NASDAQ 100 Index"), but they do not belong in a
# domestic equity comparison benchmarked against Nifty 50.
NON_DOMESTIC_KEYWORDS = (
    "gold",
    "silver",
    "commodit",
    "nasdaq",
    "s&p",
    "us equity",
    "us specific",
    "us bluechip",
    "global",
    "international",
    "overseas",
    "feeder",
    "world",
    "europe",
    "china",
    "japan",
    "asia",
    "emerging",
    "brics",
)


def is_domestic_equity(name: str | None) -> bool:
    lowered = (name or "").lower()
    return not any(word in lowered for word in NON_DOMESTIC_KEYWORDS)


def filter_equity_schemes(rows: list[dict], include_fof: bool = False) -> list[dict]:
    """Name-based pre-filter for direct-plan growth equity schemes. Pure."""
    seen: dict[str, dict] = {}
    for row in rows:
        name = (row.get("scheme_name") or "").strip()
        lowered = name.lower()
        code = str(row.get("scheme_code") or "")
        if not code:
            continue
        if "direct" not in lowered or "growth" not in lowered:
            continue
        if "idcw" in lowered or "dividend payout" in lowered:
            continue
        if any(word in lowered for word in DEBT_KEYWORDS):
            continue
        if not include_fof and "fund of fund" in lowered:
            continue
        if not any(word in lowered for word in EQUITY_KEYWORDS):
            continue
        if not is_domestic_equity(name):
            continue
        seen[code] = {"scheme_code": code, "scheme_name": name}
    return sorted(seen.values(), key=lambda item: item["scheme_name"])


def catalogue_schemes(include_fof: bool = False) -> list[dict]:
    """Direct-plan growth schemes that hold equity, from the AMFI file.

    This is a name-based pre-filter only; the category from mfapi is stored
    later and is authoritative. Debt, liquid, gilt and IDCW variants are
    removed so the fund universe stays comparable.
    """
    frame = parse(download())
    return filter_equity_schemes(frame.to_dicts(), include_fof)
