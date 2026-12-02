"""Check SEC EDGAR access without touching the database."""

from __future__ import annotations

from sm.connectors import edgar

for ticker in ("USEXAMPLE", "USSAMPLE1"):
    try:
        cik = edgar.resolve_cik(ticker)
        payload = edgar.fetch(cik)
        facts = payload.get("facts", {})
        print(f"{ticker}: CIK {cik} ok, fact groups={len(facts)}", flush=True)
        rows = edgar.parse_companyfacts(payload, years=5)
        print(f"   parsed rows: {len(rows)}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"{ticker}: ERR {type(exc).__name__}: {exc}", flush=True)
