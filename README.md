# Investment Intelligence System

Personal decision-support for Indian equities, Indian mutual funds, and US stocks.
Fundamental + technical + behavioural + regime + sentiment + macro, fused into an
action with triggers and an invalidation condition.

**Design rule:** deterministic code decides; the LLM narrates. See
[`docs/BLUEPRINT.md`](docs/BLUEPRINT.md).

> **Not investment advice.** This is a personal research tool. It produces
> evidence, ranks, and base rates — not buy or sell calls. Verify every number
> against the primary filing or exchange source before acting on it.

## Cost

₹0 by default. Everything runs locally on free, authoritative sources, and the
reasoning layer uses your local OpenCode CLI (free models by default).

| Concern | Source |
|---|---|
| India prices | NSE bhavcopy |
| Fundamentals (India) | NSE/BSE XBRL |
| Mutual fund NAV | AMFI `NAVAll.txt` |
| US prices | yfinance / Stooq |
| US fundamentals | SEC EDGAR |
| Macro | FRED, RBI |
| News | RSS, GDELT, Finnhub free tier |
| Brain | OpenCode CLI (free models by default) |

## Quick start

```powershell
uv sync
uv run sm init
uv run sm doctor --network
uv run sm ingest mf-nav
uv run sm ingest bhavcopy --date 2026-11-20
uv run sm status

# Zerodha (Console exports — no API key, no login)
uv run sm import zerodha-tradebook samples\zerodha_tradebook_sample.csv
uv run sm portfolio
uv run sm xirr

uv run sm think "Explain what point-in-time fundamental data means in one paragraph."
```

## Commands

| Command | Purpose |
|---|---|
| `sm init` | Create `data/warehouse.duckdb` |
| `sm status` | Row counts and freshness |
| `sm doctor [--network]` | Check CLI, warehouse, free endpoints |
| `sm ingest mf-nav` | AMFI daily NAV for every scheme |
| `sm ingest mf-history` | Full NAV history per held fund (mfapi.in) |
| `sm mf-risk` | ERC across funds, category and single-fund caps |
| `sm ingest bhavcopy -d YYYY-MM-DD` | NSE EOD prices |
| `sm import zerodha-tradebook PATH` | Executions → FIFO lots + realised P&L |
| `sm import zerodha-holdings PATH` | Snapshot fallback (no buy dates) |
| `sm import zerodha-xlsx PATH` | Zerodha Console XLSX: equity + funds |
| `sm import indmoney PATH` | INDmoney US holdings and/or trades |
| `sm us` | US holdings in USD and INR |
| `sm ingest us-prices` | Price history for every US position |
| `sm us-risk` | ERC across US holdings |
| `sm networth` | Equity + funds + US, combined |
| `sm import corporate-actions PATH` | Splits/bonuses/dividends, replayed into lots |
| `sm import mf-holdings PATH` | Fund units, matched to AMFI scheme codes |
| `sm portfolio` | Positions, unrealised P&L, LT/ST split |
| `sm mf` | Fund valuation at each scheme's latest NAV |
| `sm xirr` | Money-weighted annual return (includes dividends) |
| `sm ingest nse --symbol SYMBOL` | Indian annual fundamentals from NSE XBRL (incl. banks) |
| `sm fundamentals --symbol SYMBOL` | Indian annual ratios and growth |
| `sm ingest prices --symbol SYMBOL --benchmark` | Adjusted price history for indicators |
| `sm technical --symbol SYMBOL` | Trend, momentum, relative strength, volatility |
| `sm score` | Fundamental quality ranking |
| `sm ingest regime --index "NIFTY 50"` | Constituents, index/VIX history, regime state |
| `sm regime` | Trend, breadth, VIX, drawdown → risk state |
| `sm ingest flows` | Latest FII/DII cash activity |
| `sm flows` | FII/DII positioning (neutral until 5 sessions) |
| `sm ingest macro` | US10Y, DXY, Brent, USD/INR |
| `sm macro` | Macro stress, transmission, portfolio beta |
| `sm import research FILE` | Context CSV: policy, themes, startups, macro events |
| `sm macro-context` | Fed/RBI, bonds, flows, China, policy, tech, crypto, commodities, climate |
| `sm exposures` | Symbol-to-theme map derived from macro context |
| `sm ingest macro-news --topic all` | Live headlines for Fed/RBI, policy, China, tech, crypto, commodities, climate |
| `sm macro-news` | Stored macro headlines grouped by topic |
| `sm validate-exposure` | Event study: do macro stances precede forward returns? |
| `sm ingest insider --symbol SYMBOL` | Promoter/insider disclosures |
| `sm insider --symbol SYMBOL` | Insider buys/sells and cluster flag |
| `sm ingest bhavcopy-range --days 40` | Backfill delivery history |
| `sm delivery --symbol SYMBOL` | Delivery trend: accumulation or distribution |
| `sm ingest news --symbol SYMBOL` | Headlines from Google News RSS |
| `sm sentiment --symbol SYMBOL` | Decayed tone + event flags |
| `sm validate --horizon 21` | Walk-forward IC / spread of a score |
| `sm risk --index "NIFTY 50"` | ERC allocation, caps, regime deployment, trim plan |
| `sm risk --universe current` | Rebalance only what you already hold |
| `sm risk --method inverse_vol` | Fall back to inverse-volatility weights |
| `sm analyze --symbol SYMBOL` | All engines, validation-aware, no action label |
| `sm ingest edgar --symbol US_SYMBOL` | US fundamentals from SEC EDGAR (resolves CIK) |
| `sm ingest prices --symbol US_SYMBOL --market US --benchmark` | US price history |
| `sm technical --symbol US_SYMBOL --market US` | US technical state |
| `sm analyze --symbol US_SYMBOL --market US` | US analysis, India-only signals skipped |
| `sm analyze --symbol SYMBOL --narrative` | Grounded LLM narration over the fact pack |
| `sm ingest us-fundamentals` | EDGAR fundamentals for every US position |
| `sm refresh` | Prices, regime, news, insider, technicals for holdings |
| `sm dashboard` | Local Streamlit dashboard |
| `sm ingest congress --ticker US_SYMBOL` | US congressional STOCK Act trades |
| `sm ingest usaspending --symbol US_SYMBOL --name "Example Corp"` | US federal contracts/grants |
| `sm policy --symbol SYMBOL` | Government incentives and orders |
| `sm govt --symbol US_SYMBOL` | US federal awards |
| `sm smart-money --symbol US_SYMBOL --market US` | Congress trades / India insider |
| `sm themes --symbol SYMBOL` | Future-theme exposure |
| `sm startups --sector defence` | Private-market deals |
| `sm us-xirr` / `sm us-lots` | US money-weighted return and tax lots |
| `sm regime --market US` | S&P 500 / VIX regime |
| `sm regime-history --days 30` | Daily regime series |
| `sm mf-score` | Fund returns, Sharpe, drawdown, downside capture |
| `sm overlap` | Pairwise fund overlap |
| `sm watch add/list` | Watchlist |
| `sm digest` | Local Markdown digest (no email) |
| `sm screen --market IN` | Ranked candidates with the evidence per name |
| `sm screen --sleeve funds` | Fund shortlist with duplication notes |
| `sm screen --sleeve commodities` | Commodity tracker price position |
| `sm screen --sleeve niche` | Small/mid cap with volatility and drawdown |
| `sm screen --sleeve startup` | Listed new-age companies |
| `sm screen --sleeve policy` | Policy-linked names (not politician-owned) |
| `sm screen --sleeve congress` | US congressional net flow |
| `sm import startup-list` | Curated listed-startup list |
| `sm brief` | Full research note → `reports/research_YYYY-MM-DD.md` |
| `sm coverage` | Priced vs scored symbols per market |
| `sm ingest regime --index "NIFTY 500"` | Nifty 500 constituents + prices |
| `sm ingest nse-universe` | Ind-AS fundamentals for an index's constituents |
| `sm ingest insider-universe` | Promoter/insider PIT for an index's constituents |
| `sm ingest news-universe` | Headlines + persisted sentiment for an index |
| `sm ingest congress-universe` | US congressional trades across the S&P 500 |
| `sm ingest awards-universe` | US federal awards for S&P 500 companies |
| `sm ingest us-universe` | S&P 500 constituents, prices, EDGAR facts |
| `sm ingest mf-universe` | NAV history for direct-growth equity funds |
| `sm ingest events` | Fold macro/policy events into the event log |
| `sm ingest announcements --symbol X` | NSE corporate announcements into the event log |
| `sm ingest event-calendar` | Upcoming NSE board meetings |
| `sm events --days 30` | Dated event log |
| `sm events --upcoming 30` | Scheduled events |
| `sm event-study --category policy` | Base rate: what happened after this kind of event |
| `sm react SYMBOL` | This stock's own reaction history |
| `sm history SYMBOL` | Event timeline for one stock |
| `sm event-add --date YYYY-MM-DD --title ...` | Add a dated event by hand |
| `sm import events FILE.csv` | Bulk-import dated events (geopolitics, budgets) |
| `sm ingest positioning` | Nifty PCR from the option chain |
| `sm positioning` | Latest PCR and put/call OI |
| `sm ingest bulk-block --days 30` | NSE bulk/block deals into smart money |
| `sm fundamentals --isin CIK:0000320193` | US annual ratios and growth |
| `sm daily` | AMFI NAV + latest NSE bhavcopy |
| `sm think "..."` | One-shot brain call, logged to `llm_usage` |

Research collection prompts: [`docs/RESEARCH_PROMPT.md`](docs/RESEARCH_PROMPT.md) for
company disclosure, [`docs/MACRO_RESEARCH_PROMPT.md`](docs/MACRO_RESEARCH_PROMPT.md)
for rates, bonds, flows, China, policy-makers, future tech, crypto, commodities and climate,
and [`docs/MACRO_BACKFILL_PROMPT.md`](docs/MACRO_BACKFILL_PROMPT.md) for the
symbol-tagged 2022–2025 backfill used to test the exposure map. See
[`docs/README.md`](docs/README.md) for the full index.

Zerodha exports: Console → Reports → **Tradebook** (preferred), or
Console → Portfolio → Holdings → download (fallback). Sample files are in
`samples/`, including corporate actions and fund holdings.

## Daily automation

```powershell
uv run sm daily        # test it once
powershell -ExecutionPolicy Bypass -File scripts\register_daily.ps1
```

Registers "SM Daily Ingest" for weekdays at 19:10, using the full path to `uv`
so Task Scheduler does not depend on your PATH.

## Correctness rules enforced in code

- **Never guess a corporate action.** If a sell exceeds tracked lots, the
  importer reports `unallocated_qty` and asks for the split/bonus.
- **Never fuzz a fund name into the wrong fund.** Matching uses identity tokens
  with Direct/Regular and Growth/IDCW as hard filters, rejects near-ties, and
  prints ranked candidates when unsure.
- **Never hide a stale valuation.** A PE from a filing older than 18 months is
  labelled `*`; a filing older than three years produces no score at all. A
  price/EPS mismatch (split or units) is flagged with no valuation rather than
  shown as a fake cheap multiple.
- **Negative equity is not cheap.** P/B, ROE and D/E are undefined when book
  equity is negative, and a non-financial with negative equity gets the worst
  balance-sheet score.
- **Never score a bank like a manufacturer.** Banks and NBFCs are scored on ROA
  and equity/assets, not debt-to-equity or operating margin.
- **A composite needs at least three of five pillars.** One or two ratios is
  not a quality score.

## Configuration

All settings are optional. Copy `.env.example` to `.env` and edit locally; the
file is ignored by Git. The most useful variables are:

| Variable | Default | Purpose |
|---|---|---|
| `SM_DATA_DIR` | `data` | Local warehouse and raw-download directory. |
| `SM_TIMEZONE` | `Asia/Kolkata` | Timestamps and market-day handling. |
| `SM_OPENCODE_CLI` | auto-discovered | Path to `opencode-cli` if discovery fails. |
| `SM_BRAIN_MODEL` | `opencode-go/hy4-flash-free` | Model used for grounded narration. |
| `SM_BRAIN_TIMEOUT_S` | `240` | Per-call brain timeout. |
| `SM_SEC_UA` | generic research UA | SEC EDGAR User-Agent; set a real contact. |
| `FRED_API_KEY` | unset | Optional FRED key for macro series. |

## Project layout

```
src/sm/
  cli.py                 # Typer entrypoint and command wiring
  config.py              # SM_* settings
  db.py / schema.sql     # DuckDB warehouse
  connectors/            # Free data sources (NSE, AMFI, EDGAR, RSS, FRED, ...)
  importers/             # Broker, fund, corporate-action and research CSVs
  features/              # Technical, fundamental, regime, macro, sentiment
  scoring/               # Quality and technical ranking
  portfolio/             # Lots, XIRR, allocation, tax, cross-sleeve views
  research/              # Screens, briefs, event studies
  backtest/              # Walk-forward validation
  brain/                 # OpenCode narration bridge
  ui/                    # Local Streamlit dashboard
  seeds/                 # Small committed seed data
tests/                   # Pytest suite
scripts/                 # Operations and dev diagnostics (see scripts/README.md)
docs/                    # Blueprint, events, research prompts
samples/                 # Synthetic CSV examples (safe to publish)
data/                    # Local downloads and warehouse (ignored)
reports/                 # Generated notes and digests (ignored)
```

## Privacy

No portfolio data is committed. `data/`, `reports/`, and `.env` are ignored;
sample files use placeholder symbols (`EXAMPLE`, `SAMPLE1`). The repository does
contain public product data — a curated listed-startup seed and default
commodity-tracker instruments — but no user holdings, tradebook, fund portfolio,
account number, or net-worth figure. Run `git status --ignored` to confirm what
stays local.

## Development

```powershell
uv sync
uv run pytest -q
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
```

The test suite uses synthetic fixtures and temporary DuckDB files, so it does
not need network access or a real portfolio. See
[`CONTRIBUTING.md`](CONTRIBUTING.md) for the pull-request checklist.

## Brain notes

- Auto-discovers the desktop CLI; override with `SM_OPENCODE_CLI`.
- Default model: `opencode-go/hy4-flash-free` (cost 0).
- Every call records model, cost, tokens, latency, and session in `llm_usage`.
- `--archived` keeps scripted sessions out of the UI.
- Escalate models deliberately; see blueprint §8.2.

## Coverage and known gaps

Coverage is data-dependent. Run `sm coverage` after ingestion to see the local
counts; this repository ships no warehouse or portfolio data.

- India: Nifty 500 prices, fundamentals, insider/PIT, news + sentiment, delivery %.
- US: S&P 500 prices, EDGAR fundamentals, federal awards, congressional trades.
- Funds: direct-growth equity scheme NAV history.
- Events: NSE announcements, board-meeting calendar, macro/policy events.

Known gaps, all data-side:

- **Indian fundamentals can lag the newest fiscal year** in the free feed. PE is
  real but trailing on the latest available EPS, printed with a footnote.
- **Some Nifty 500 names are unscored** — mostly insurers (separate taxonomy) and
  recent listings with no completed annual XBRL yet. They appear in the
  high-risk screens flagged `no fundamentals` rather than being ranked.
- **Fund expense ratios are not ingested**, so the fund table cannot rank cost.
- **Participant-wise F&O OI** is unavailable from the free feed.
- **Congressional trades are quota-limited.** The free source (bargo.ai) allows
  a small burst of requests, then returns 429 well beyond a 60-second pause.
  Coverage depends on how many runs you have completed. `sm ingest
  congress-universe` is resumable: rerun it later and it continues where it
  stopped without refetching. No coverage counts are committed here.

## Next

The next high-value additions are a broker-agnostic import path (Zerodha,
Upstox, Angel One, Dhan), fund expense ratios, and a validated ranking signal.
The decision layer stays blocked until a component validates out of sample.

## Contributing

Issues and pull requests are welcome. Start with
[`CONTRIBUTING.md`](CONTRIBUTING.md); it covers setup, the style rules, and the
privacy checklist (no broker exports, account numbers, `.env` files, or
personal portfolio data). Security reports should follow
[`SECURITY.md`](SECURITY.md) rather than a public issue.

## License

MIT — see [`LICENSE`](LICENSE).

*Personal research tool. Not investment advice. Verify all data independently.*
