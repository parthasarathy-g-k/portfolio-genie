# Scripts

Two kinds of scripts live here. Importable application logic stays in `src/sm/`;
these are thin command-line wrappers and development probes.

## `scripts/` — operations

| Script | Purpose |
|---|---|
| `build_universe.ps1` | Price history + Nifty 500 fundamentals, then score and write a brief. |
| `build_all.ps1` | Add mid/small-cap coverage and the startup list. |
| `build_rest.ps1` | Retry skipped filings, then build the US and fund universes. |
| `build_remaining.ps1` | Populate news, sentiment, congressional trades, awards and delivery history. |
| `daily.ps1` | Daily NAV + bhavcopy ingest, then refresh holdings. |
| `register_daily.ps1` | Register `daily.ps1` with Windows Task Scheduler. |
| `ingest_universe_prices.py` | Batched, retrying price-history backfill for an index. |
| `rebuild.py` | Re-run FIFO lot matching for one account. |
| `dbq.py` | Run one read-only SQL query against the warehouse. |
| `clear_news.py` | Delete stored headlines for one symbol before re-ingesting. |

Examples:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_universe.ps1
uv run python scripts\dbq.py "SELECT count(*) FROM prices_history"
uv run python scripts\clear_news.py EXAMPLE
```

## `scripts/dev/` — diagnostics

These are exploratory tools used while reverse-engineering free data sources or
debugging an import. They are not part of the supported CLI and may change.

- `*_probe.py` — inspect an upstream endpoint or payload shape.
- `*_dump.py` — print raw/parsed rows for one symbol or filing.
- `inspect_*.py` — inspect a local CSV/XLSX export. Pass paths as arguments;
  nothing is hardcoded to a personal folder.
- `debug_*.py` — trace a portfolio or allocation calculation.
- `event_study_poc.py` — event-study proof of concept.
- `fix_pre_split_isin.py` — replay pre-split tradebook rows onto a new ISIN.

Run one with the project environment, for example:

```powershell
uv run python scripts\dev\inspect_xlsx.py path\to\export.xlsx
uv run python scripts\dev\probe_ua.py
```

## Rules for new scripts

- Put anything reusable in `src/sm/` and keep the script thin.
- Never hardcode a personal path, account number, broker filename, or portfolio
  value. Accept paths as arguments and print them without assuming a user name.
- Do not write generated output into the repository root; use `data/` or
  `reports/`, both of which are ignored.
