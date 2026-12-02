# Investment Intelligence System — Implementation Blueprint

**Scope:** Indian equities (NSE/BSE), Indian mutual funds, US stocks/ETFs.
**Goal:** For every holding and every candidate, produce a defensible, reproducible answer to *"what should I do with this, and why?"* across fundamentals, technicals, positioning/behaviour, market regime, sentiment, and global macro.

> **Data note:** this repository ships no portfolio, holdings, tradebook, or
> warehouse data. Examples use placeholder symbols. Any counts or results depend
> on the local warehouse you build with the ingestion commands.

> **Build status — 29 Nov 2026.** Phase 0 and Phase 1 complete; Phase 2 started.
>
> Working end-to-end: AMFI NAV, NSE bhavcopy, Zerodha tradebook → FIFO lots →
> positions → XIRR (dividends included), corporate actions (split/bonus/dividend),
> MF holdings → AMFI match → valuation, **Indian fundamentals from NSE XBRL
> (corporate and bank filings)**, SEC EDGAR fundamentals, **fundamental quality
> scorer**, **technical engine with price history**, **market regime**
> (trend/breadth/VIX/drawdown), **FII/DII positioning**, **global macro**
> (US10Y/DXY/Brent/USDINR stress, transmission, portfolio beta), **insider
> disclosures**, **delivery-percentage trend**, **headline sentiment and event
> flags**, **walk-forward validation**, daily ingest, Windows Task Scheduler
> script. The test suite passes. Brain calls log at `cost=$0.000000`.
>
> **Validation results, stated plainly.** Five years, 50 Nifty constituents,
> 47–49 monthly rebalances:
> - Technical trend score: IC −0.031 at 21d (t = −0.90), −0.036 at 63d
>   (t = −1.00). No edge. The contrarian variant is +0.040 / +0.032
>   (t < 1.3), i.e. inconclusive, not a rescued signal.
> - Factor decomposition: only **volume** has a consistent positive sign
>   (+0.040 at 21d, ≈0 at 63d). Trend, momentum and relative strength are
>   negative at both horizons. Low volatility *underperforms* at 63d
>   (−0.108, t = −3.04), but that is one regime.
> - Fundamental quality score, 19 large caps: IC −0.004 at 63d, −0.089 at
>   126d, **−0.123 at 252d (t = −2.11**, spread −6.85%). The composite is
>   anti-predictive in this sample.
> - Fundamental decomposition at 252d: **valuation +0.246 (t = 3.48)** and
>   **cash quality +0.168** work; **profitability −0.235 (t = −4.08)** and
>   **balance sheet −0.398 (t = −5.39)** destroy the composite. A
>   valuation/cash variant scores +0.200 (t = 3.01) overall but decays to
>   **+0.032 in the second half** of the sample. Not stable enough to trust.
>
> Conclusion: no score currently earns an action label. The decision layer
> stays blocked until a component validates out of sample.
>
> The XBRL parser reads the filing itself: declared rounding, consolidated
> context, component debt, and ISIN — so Indian fundamentals join to a broker
> tradebook with no ticker mapping. It is verified against public FY24 filings
> for large-cap IT and banking names, not against a ticker mapping table.
>
> Scoring is deliberately split into visible engines rather than one opaque
> number. `sm analyze` shows fundamental quality, technical state, regime,
> positioning and sentiment side by side and **still refuses to emit an action
> label**, because validation says neither ranking score has a reliable edge.
> Valuation is skipped when the latest filing is older than 18 months rather
> than dividing today's price by stale EPS.
>
> Regime inputs that work: Nifty trend vs 50/200 DMA, 50/200 cross, drawdown,
> India VIX percentile, and breadth across the 50 official Nifty constituents.
> FII/DII cash data is available only for the latest session, so the warehouse
> accumulates it and the score stays neutral until five sessions exist.
> Option-chain/PCR and participant-wise OI endpoints are unavailable in this
> feed, so those signals are not built rather than approximated.
>
> Six gotchas found in the wild, all handled in code:
> 1. AMFI `NAVAll.txt` is now **8 fields** (Plan/Option inserted before NAV).
> 2. Bhavcopy has **no ISIN**; symbol is the only bridge to a broker tradebook.
> 3. AMFI **NAV dates are staggered per scheme**. A global `max(nav_date)` covers
>    only ~635 of 14,486 schemes; "latest NAV" must be computed per scheme.
> 4. EDGAR 10-Ks repeat prior-year comparatives under a new `filed` date. Counting
>    them double-counts debt; the parser keeps the **first** filing per period.
> 5. Fund-name fuzzy matching silently mapped "Flexi Cap" to "Liquid". Matching is
>    now token-overlap with Direct/Regular and Growth/IDCW as hard filters, plus a
>    near-tie rejection and ranked suggestions.
> 6. Archived Ind-AS instances are sometimes malformed: facts reference
>    `<context>` ids that were never written, and older filings attach the
>    consolidated context to a dimension. The parser now rebuilds the period from
>    the filing's own `DateOfStartOfReportingPeriod` / `DateOfEndOfReportingPeriod`
>    facts, and selects contexts by the presence of `RevenueFromOperations` rather
>    than by dimension count.
> 7. Banks are flagged `bank=B` with `Non-Ind-AS`, use `InterestEarned`/`Income`
>    instead of `RevenueFromOperations`, and report equity as `Capital` +
>    `ReservesAndSurplus`. D/E is meaningless for a bank (deposits are not debt),
>    so the scorer uses ROA and equity/assets instead.
>
> **Allocation/risk layer is built** (`sm risk`): equal-risk-contribution (ERC)
> weights from the covariance matrix, inverse-vol fallback, 8% single-name cap,
> 25% industry cap, 20-position cap, regime-scaled deployment (risk-on 100%,
> neutral 80%, risk-off 55%, crisis 30% of the investable base), and tax-aware
> trim plans that prefer long-term lots. On a representative Nifty 50 universe
> the allocator produces a diversified book; exact weights depend on the local
> price history. Caps are re-enforced after position pruning, and deployment is
> reduced if caps bind.
>
> **US support** now covers price history, technicals, EDGAR fundamentals via
> ticker→CIK resolution, and `sm analyze --market US`. India-only signals
> (insider, delivery, FII/DII, local regime, local news) are skipped rather
> than misapplied.
>
> **Live portfolio import verified:** Zerodha Console equity + funds XLSX, and
> INDmoney US holdings + trades. Holdings carry long-term/short-term quantity,
> so tax-aware trims work without
> a tradebook; exact XIRR still requires one. `sm risk --universe current`
> rebalances the held sleeve; `--universe index` builds a Nifty 50 model book.
> Allocation excludes any series with an unadjusted split or missing history
> and reports it, rather than modelling bad prices.
>
> **All three sleeves now have risk allocation:** Indian equity (`sm risk`),
> mutual funds (`sm mf-risk`, using full NAV history from mfapi.in), and US
> (`sm us-risk`). Both sleeve allocators exclude short-history names and report
> them rather than modelling bad prices. Cross-sleeve allocation (equity/funds/
> US split) remains a policy choice, not an optimiser.
>
> **App layer:** local Streamlit dashboard (`sm dashboard`) with Overview,
> Indian equity, Funds, US, Research and Data health. **Grounded narrator**
> (`sm analyze --narrative`) sends a JSON fact pack to the OpenCode brain and
> rejects numbers absent from the pack; a live sample-symbol run returned 0%
> unmatched numbers at `cost=$0.000000`. **`sm refresh`** updates held prices, regime,
> news, insider and technicals; `scripts/daily.ps1` chains it after `sm daily`
> for Task Scheduler.
>
> US fundamentals now load from EDGAR for most equity positions; ETFs and
> some foreign filers have no usable us-gaap company facts.
>
> **Alternative dimensions built:** US congressional trades (free Bargo API),
> US federal contracts and grants (USAspending API), India policy/incentive
> events, future-theme exposure, India disclosed smart money, and startup
> funding rounds. `sm analyze` now shows policy, government awards, themes and
> congress rows when data exists.
>
> **Hard data limitation:** India has **no STOCK Act equivalent**. MPs disclose
> assets in election affidavits, not securities trades, so "politician money"
> cannot be tracked as transactions. What exists is promoter/insider PIT,
> bulk/block deals, and shareholding changes; those are imported as research
> CSVs. Do not treat any of these as validated alpha — they are context only.
>
> **Remaining build items are now done** except email and the scheduler:
> tax estimate includes 4% cess and the ₹1.25L LTCG exemption; US FIFO lots,
> XIRR and tax term; US regime (S&P/VIX/breadth); fund quality score; fund
> overlap engine (data pending); watchlist; local Markdown digest; startup
> read-through; and a 1,036-day regime history backfill.
>
> Still data-blocked, not code-blocked: some US positions have no usable
> US-GAAP facts; Indian politician trades do not exist publicly.
>
> **Derivatives data resolved for two of three:** Nifty PCR is computed from the
> option-chain-v3 endpoint with an explicit expiry, and bulk/block deals come
> from the `historicalOR/bulk-block-short-deals` endpoint. Participant-wise OI
> remains unavailable: every archive date variant returns 404 and the reports
> page exposes only a JS-driven checkbox, not a CSV URL. It is left null rather
> than approximated.
>
> **Research layer (`sm screen`, `sm brief`):** added to widen the universe
> beyond holdings and to produce a written note. It is a triage list, not a
> forecast: it filters on sanity rules (no stale EPS, minimum quality), orders
> by tier → quality → cheaper valuation, and prints the numbers behind every
> name. It does **not** claim the order predicts returns, because the
> walk-forward tests say it does not. Fund scoring covers every direct-growth
> equity scheme with 300+ NAV points, not just the schemes currently held, so
> comparison is possible; expense ratios are still not ingested, so cost cannot
> be ranked.
>
> **Coverage after a population pass:** news, sentiment, insider, federal
> awards, delivery and NSE announcements are populated for the local universe.
> Exact counts depend on the warehouse and are intentionally not committed.
> Congressional trades remain quota-limited by the free source (burst 429);
> the runner paces requests and resumes rather than failing.
>
> **Known data limitation — Indian fundamentals end at FY2024.** The NSE
> financial-results feed used here returns no annual Ind-AS XBRL newer than the
> fiscal year ending March 2024. As of late 2026 that makes every Indian PE a
> trailing multiple on FY2024 earnings: real, filed, but roughly two years old.
> The tool therefore computes `pe` from the latest available EPS, marks the row
> `stale_valuation`, and prints `18*` plus a footnote rather than dropping the
> name. Growth (revenue/EPS CAGR) is likewise FY2024-anchored. US fundamentals
> from EDGAR are current and unaffected.
>
> **High-risk sleeves:** `niche` (Nifty Smallcap 250 + Midcap 150), `startup`
> (curated list of listed new-age companies), `policy` (policy/award linked) and
> `congress` (US disclosed trades). These are separate because the failure modes
> differ: thin liquidity, no earnings, event dependence. Hard ceilings are 2%
> per name and 8% for the whole sleeve. **"Political leaders' stocks" is only
> possible in the US**, where congressional trades are disclosed; for India the
> equivalent does not exist publicly, and the `policy` sleeve is explicitly
> policy exposure, not evidence of any politician's ownership.
>
> This layer deliberately assumes **no alpha**. It uses validated arithmetic —
> volatility, caps, regime state, tax lots — not the unvalidated scores.
>
> **Behavioural status:** insider/PIT and delivery trends are built. FII/DII
> history accumulates one session per day (NSE publishes only the latest);
> bulk/block-deal and shareholding endpoints return 404 in this feed, and
> option-chain/PCR returns an empty object, so those signals are absent rather
> than approximated.
>
> Remaining: import live holdings to produce deltas and tax plans; equal-risk-
> contribution (covariance-aware) weights instead of inverse-vol; mutual fund
> allocation; AMFI portfolio disclosures for overlap; bulk/block and PCR if a
> reliable source appears. Some archived annual filings omit
> a balance sheet entirely — ROE and D/E stay blank for those years rather than
> being inferred.

---

## 0. The one design rule that decides whether this works

> **The model narrates. Deterministic code decides.**

Every number that reaches a recommendation must be computed by versioned Python, stored with an `as_of` date, and be re-derivable from raw data. The LLM is allowed to *explain*, *summarise*, *extract events from filings*, and *argue both sides*. It is never allowed to invent a ratio, a price, or a target.

If you break this rule, you get a system that sounds brilliant and is untestable. That is the failure mode of 95% of "AI stock analyser" projects.

Second rule: **point-in-time or it didn't happen.** Every fundamental datapoint carries two dates — `period_end` (what the number describes) and `known_at` (when the market could first have known it). All features join on `known_at`. Without this, every backtest is a lie.

Third rule: **₹0 marginal cost.** Everything runs on this laptop, on free and authoritative data, with the OpenCode Go subscription you already have as the reasoning layer. No paid data API, no VPS, no cloud warehouse. If a design needs money, redesign it.

---

## 1. What we are building (and not building)

### Building
| Module | Output |
|---|---|
| **Portfolio X-Ray** | True XIRR, allocation, overlap, risk, tax liability, concentration |
| **Fundamental Engine** | Sector-relative quality/growth/valuation/balance-sheet/governance score |
| **Technical Engine** | Trend, momentum, relative strength, structure, volatility regime |
| **Behavioural Engine** | FII/DII flows, PCR, VIX, delivery %, promoter/insider activity, MF flows, crowding — **plus your own bias ledger** |
| **Market Regime Engine** | Breadth, index valuation percentile, yield gap, risk-on/off state |
| **Sentiment Engine** | News + filing + earnings-call tone, analyst revisions, event extraction |
| **Macro/Global Engine** | Rates, USDINR, crude, DXY, Fed/RBI path, scenario transmission |
| **Decision Engine** | Action (Add/Hold/Trim/Exit/Watch), conviction, size, triggers, invalidation |
| **Narrator** | LLM write-up grounded strictly in the above, with citations |
| **Validator** | Forward-return IC, decile spread, paper-decision log vs benchmark |

### Not building (v1)
- Intraday trading / order execution
- Options strategy builder
- Crypto
- A public advisory product (see §14 — SEBI)
- A "predict tomorrow's price" model. Nobody can. Don't pretend.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  SOURCES (free-first, authoritative-first)                          │
│  NSE/BSE · AMFI · SEC EDGAR · FRED · RBI · yfinance · broker APIs   │
│  News RSS · GDELT · Finnhub · optional paid API                     │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ connectors + rate limit + retry + raw snapshot
┌───────────────────────────────▼─────────────────────────────────────┐
│  RAW LAKE      data/raw/<source>/<entity>/<date>.json|parquet       │
│                immutable, replayable, checksummed                   │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ normalise, map ISIN, adjust corp actions
┌───────────────────────────────▼─────────────────────────────────────┐
│  CURATED WAREHOUSE   DuckDB + Parquet                               │
│  instruments · prices_daily · fundamentals_q · shareholding ·       │
│  mf_nav · mf_holdings · flows · options · news · macro · positions  │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ feature build (point-in-time joins)
┌───────────────────────────────▼─────────────────────────────────────┐
│  FEATURE LAYER   technical · fundamental · behavioural · regime ·   │
│                  sentiment · macro     (one row per instrument/day) │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ normalise → score → rules → constraints
┌───────────────────────────────▼─────────────────────────────────────┐
│  DECISION ENGINE   vetoes → composite scores → portfolio fit →     │
│                    tax-aware action → sizing → triggers            │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ grounded facts only
┌───────────────────────────────▼─────────────────────────────────────┐
│  NARRATOR (LLM, tool-calling + Pydantic schema + citations)         │
└───────────────────────────────┬─────────────────────────────────────┘
                                │
        ┌───────────────────────┴───────────────────────┐
        ▼                                               ▼
   FastAPI  /api                          Streamlit (v1) → Next.js (v2)
   + Telegram/email alerts                + weekly PDF/email digest
```

**Deployment:** this laptop. `uv run sm …` plus Windows Task Scheduler. No VPS, no Kafka, no Kubernetes, no microservices. Those are for teams of 30, not for you.

---

## 3. Data layer

### 3.1 Source selection

Pick **one** authoritative source per domain and one fallback. Do not fan out to five providers for the same field — you will spend your life reconciling differences.

Zero-cost hierarchy for every field: **official/authoritative free source → exchange/broker free endpoint → open aggregator → nothing.** Never block the build waiting for a paid key. Where a row says "paid", treat it as a *later contingency only*.

#### India — prices & flows
| Domain | Primary (free) | Fallback / paid | Notes |
|---|---|---|---|
| EOD OHLCV | NSE bhavcopy (`nsearchives`) | Zerodha Kite / Upstox / Angel One / Dhan (free w/ account) | Bhavcopy is the cleanest bulk source; broker API needed for intraday |
| Intraday | Broker API | — | Only if you add intraday triggers |
| Corporate actions | NSE/BSE API | Broker API | Splits/bonus must be applied before any technical calc |
| FII/DII cash | NSE provisional | Moneycontrol/Groww scrape | Store both gross buy/sell + net |
| Participant-wise OI | NSE F&O participant file | Sensibull/StockEdge | Daily, gives FII long-short ratio |
| Option chain / PCR | NSE option chain | Broker API | Snapshot 2–3× per day, not streaming |
| Bulk/block deals | NSE/BSE | — | Strong short-term signal |
| Insider/promoter | NSE insider filings, BSE | Trendlyne | High-value governance signal |
| Shareholding | NSE/BSE quarterly | Screener | Promoter %, pledge %, MF holding |

#### India — fundamentals
| Domain | Primary | Notes |
|---|---|---|
| Financial statements | **NSE/BSE XBRL filings** (free, authoritative) | Ugly to parse, legally clean, exactly what institutions use |
| Concall transcripts | Company IR pages / BSE announcements | Free; gold for sentiment |
| Annual reports | BSE/NSE PDF | Store, extract with pdfplumber |
| Ratios/derived | Compute yourself from XBRL | Never trust a scraped ratio you can't recompute |
| Convenience layer | Screener.in (scrape — ToS grey), Tijori, FinEdge API, Trendlyne | Use for cross-check only, not as system of record |

> **Decision:** build the system of record from XBRL. Use Screener/Tijori only to *validate* your computed numbers in the first month. That single choice protects you from vendor drift and ToS risk.

#### Mutual funds
| Domain | Source | Notes |
|---|---|---|
| Daily NAV (all schemes) | **AMFI** `NAVAll.txt` | Free, official, one file. Now **8 fields** (Plan/Option inserted) — parser handles both 6- and 8-field layouts |
| Scheme master / category | AMFI + SEBI categorisation | Needed for peer grouping |
| Portfolio holdings | AMFI monthly portfolio disclosures | Fund-level stock exposure → overlap analysis |
| Expense ratio, AUM, riskometer | AMFI / scheme documents | TER is the single most predictive MF variable you control |
| Benchmark | AMFI declared benchmark | Required for alpha/beta, not Nifty-by-default |

`mfapi.in` is a convenient wrapper around AMFI — fine for prototyping, but AMFI direct is one HTTP call and has no dependency risk.

#### US
| Domain | Source | Notes |
|---|---|---|
| Prices | yfinance (free) → Polygon/Massive or EODHD when you need reliability | yfinance breaks silently; always validate last date |
| Fundamentals | **SEC EDGAR XBRL / companyfacts API** (free, authoritative) | 10-K/10-Q, no key, no rate-limit games |
| Filings + 13F + insider | SEC EDGAR full-text + Form 4 | Form 4 insider buys are a real signal |
| Earnings transcripts | Company IR / Motley Fool / API | Sentiment input |
| Analyst revisions | Finnhub / FMP | Estimate revision breadth |

#### Macro & sentiment
| Domain | Source | Cost |
|---|---|---|
| US/global macro | **FRED API** (free key) | Free |
| India macro | RBI DBIE, MoSPI, NSE index PE | Free |
| World comparison | World Bank Indicators API | Free |
| Global news | GDELT 2.0 (free, no key) | Free |
| India news | ET/Mint/Business Standard/Moneycontrol RSS + Google News RSS | Free |
| Company news + sentiment | Finnhub (free tier 60 req/min) | Free |
| Social | Reddit (PRAW), X (paid), StockTwits | Low weight, contrarian only |

**Spend recommendation:** ₹0 to start. Add **one** paid API at ~$20–30/mo (EODHD or Finnhub paid) only when free-tier reliability starts costing you more time than the subscription. Budget table in §13.

### 3.2 Storage

**DuckDB + Parquet** for analytics. **SQLite** for app state (watchlists, decisions log, backtest runs, LLM usage). Two files, no servers, no cost.

Why DuckDB: columnar, zero-ops, reads Parquet directly, handles 10 years × 5,000 instruments × 20 fields (~350M rows) comfortably on a laptop. TimescaleDB/ClickHouse are for when you have live tick ingestion and a team — not now.

```
data/
  raw/nse/bhavcopy/2026/11/20.parquet     # immutable
  raw/amfi/nav/2026-11-20.txt
  raw/edgar/CIK0000320193/companyfacts.json
  curated/prices_daily.parquet
  curated/fundamentals_q.parquet
  warehouse.duckdb
```

Parquet partitioned by `year/month` for prices; single file per table for slow-moving data.

### 3.3 Core schema (minimum viable)

```sql
-- Identity: ISIN is the only stable key. Symbols change, tickers collide.
CREATE TABLE instruments (
  isin            VARCHAR PRIMARY KEY,
  nse_symbol      VARCHAR,
  bse_code        VARCHAR,
  yahoo_symbol    VARCHAR,
  name            VARCHAR,
  asset_class     VARCHAR,   -- equity_in | equity_us | mf | etf | debt | gold
  sector          VARCHAR,
  industry        VARCHAR,
  currency        VARCHAR,
  listing_date    DATE,
  is_active       BOOLEAN
);

CREATE TABLE prices_daily (
  isin VARCHAR, trade_date DATE,
  open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
  volume BIGINT, turnover DOUBLE, delivery_qty BIGINT,
  adj_close DOUBLE,          -- split/bonus/dividend adjusted
  source VARCHAR,
  PRIMARY KEY (isin, trade_date)
);

CREATE TABLE corporate_actions (
  isin VARCHAR, ex_date DATE, action_type VARCHAR,  -- split|bonus|div|rights
  ratio DOUBLE, amount DOUBLE, source VARCHAR
);

-- The point-in-time table. This is the heart of the system.
CREATE TABLE fundamentals_q (
  isin VARCHAR,
  period_end DATE,        -- quarter the numbers describe
  known_at   DATE,        -- filing/announcement date  <-- join on THIS
  fiscal_year INT, quarter INT, consolidated BOOLEAN,
  revenue DOUBLE, ebitda DOUBLE, pat DOUBLE, eps DOUBLE,
  total_debt DOUBLE, cash DOUBLE, net_worth DOUBLE,
  cfo DOUBLE, capex DOUBLE, receivables DOUBLE, inventory DOUBLE,
  shares_out DOUBLE, source VARCHAR, raw_url VARCHAR,
  PRIMARY KEY (isin, period_end, consolidated, known_at)
);

CREATE TABLE shareholding_q (
  isin VARCHAR, period_end DATE, known_at DATE,
  promoter_pct DOUBLE, promoter_pledge_pct DOUBLE,
  fii_pct DOUBLE, dii_pct DOUBLE, mf_pct DOUBLE, retail_pct DOUBLE
);

CREATE TABLE mf_nav (
  scheme_code VARCHAR, nav_date DATE, nav DOUBLE, aum DOUBLE,
  plan VARCHAR, category VARCHAR, benchmark VARCHAR, ter DOUBLE,
  PRIMARY KEY (scheme_code, nav_date)
);

CREATE TABLE mf_holdings (
  scheme_code VARCHAR, as_of DATE, isin VARCHAR, weight DOUBLE
);

CREATE TABLE flows_daily (
  trade_date DATE, category VARCHAR,  -- fii_cash|dii_cash|fii_idx_fut|...
  buy DOUBLE, sell DOUBLE, net DOUBLE, source VARCHAR
);

CREATE TABLE positions (
  account VARCHAR, isin VARCHAR, scheme_code VARCHAR,
  qty DOUBLE, avg_cost DOUBLE, first_buy DATE,
  currency VARCHAR, lot_id VARCHAR
);
```

**Lot-level positions**, not average cost. You cannot do tax-aware selling or FIFO/LTCG logic without lots.

### 3.4 Data quality gate (run before every feature build)

Fail the pipeline loudly on:
- `max(trade_date)` older than last trading day
- price jump > 40% with no corporate action on record → likely unadjusted split
- OHLC inconsistency (`high < low`, `close` outside `[low, high]`)
- fundamental row where `known_at < period_end`
- duplicate `(isin, trade_date)` after dedupe
- > 5% of universe missing volume on a trading day
- NAV date gaps > 3 days for an active scheme
- currency/ticker mapping miss rate > 0.5%

Store a `data_health` row per run and surface it on the dashboard. **Stale data must visibly say "stale".** Silent staleness is how people lose money.

---

## 4. The six analytical engines

Each engine outputs **sub-scores in 0–100**, plus the raw feature values that produced them. Never store only the score.

### 4.1 Fundamental engine

Sector-relative, not absolute. A 15% ROE is mediocre for a bank and excellent for a cement company.

**Sub-scores:**

| Sub-score | Inputs | Weight (long-term) |
|---|---|---|
| Profitability | ROE, ROCE, gross/EBITDA margin level & 3y trend, CFO/EBITDA | 20% |
| Growth | Revenue/PAT/EPS CAGR 3y & 5y, YoY acceleration, growth consistency (years positive) | 20% |
| Balance sheet | Net debt/EBITDA, interest coverage, D/E, working-capital days trend | 15% |
| Cash quality | CFO/PAT (3y avg), accruals ratio, FCF yield, receivable-days drift | 15% |
| Valuation | PE/PB/EV-EBITDA vs own 5y percentile **and** sector; PEG; FCF yield; reverse-DCF implied growth | 20% |
| Governance | Promoter holding trend, pledge %, auditor changes/qualifications, related-party, board independence | 10% |

**Normalisation:**

```
z      = (x - median_sector) / (1.4826 * MAD_sector)
z      = clip(z, -3, +3)
score  = 100 * Phi(z)          # 0..100, sector-relative percentile
```

Use median/MAD, not mean/std — financial ratios have fat tails and one 200x PE outlier destroys a mean.

**Hard vetoes (override every score):**
- Auditor resignation or qualification on going-concern
- Promoter pledge > 30% of holding, or rising pledge trend
- Promoter selling > 2% in 12m with no disclosed reason
- CFO negative for 3 consecutive years while PAT positive
- Debt covenant breach / rating downgrade to default
- Regulatory ban, fraud probe, or trading suspension
- Receivables growing > 2× revenue growth for 2+ years

**Earnings-quality flag** (not a veto, but caps the score at 55):
- CFO/PAT < 0.6 over 3y
- Inventory days +50% while revenue flat
- Frequent "one-off" gains in PAT
- Auditor or CFO turnover twice in 3 years

**Valuation honesty:** DCF output is a *range*, never a point. Run bear/base/bull with explicit WACC and terminal growth. If the current price requires > 20% terminal growth to justify, say so — that is the output, not a fake intrinsic value.

### 4.2 Technical engine

Technical analysis here is **not** a prediction engine. Its job is threefold: (a) time entries/exits, (b) detect that the market disagrees with your fundamental view, (c) size stops. Weight it accordingly.

| Sub-score | Inputs |
|---|---|
| Trend | Price vs 50/200 DMA, DMA slope, ADX(14), higher-high/higher-low structure |
| Momentum | 12-1, 6m, 3m return; RSI(14); MACD histogram; % from 52w high |
| Relative strength | 3m/6m return vs sector index and vs Nifty/S&P |
| Volume confirmation | OBV slope, volume vs 20d avg on up/down days, delivery % |
| Structure | Distance to support/resistance, breakout with volume, gap behaviour |
| Volatility regime | ATR%, realised vol percentile, Bollinger width percentile |

Rules of thumb worth encoding:
- Momentum + volume + RS all positive → trend regime, let winners run
- Price > 200DMA but RS deteriorating → distribution risk, trim into strength
- RSI > 80 with volume divergence → do not add, consider partial exit
- Breakout with delivery % < 40% → likely speculative, don't chase
- 52w-low + falling volume → base-building watch, not a buy

**Multi-timeframe rule:** never take a signal that contradicts the weekly trend unless it is a deliberate mean-reversion trade with a tight stop and small size. Label it as such.

### 4.3 Behavioural / positioning engine

This is where most retail systems are blind, and where Indian markets give unusually rich free data.

**Market positioning (external):**
| Signal | Interpretation |
|---|---|
| FII cash net (5d, 20d cumulative) | Sustained outflow = supply overhang |
| FII index-futures long-short ratio | > 70% crowded long, < 30% crowded short |
| DII net (5d, 20d) | Domestic absorption capacity; divergence from FII is informative |
| Nifty PCR (OI) | > 1.4 complacent/over-hedged, < 0.7 fearful |
| India VIX percentile (1y) | < 20th = complacency, > 80th = capitulation zone |
| Delivery % vs 20d avg | Real accumulation vs intraday churn |
| Bulk/block deals | Who is accumulating, at what premium/discount |
| Promoter/insider buys | Strongest single governance signal |
| MF category flows + SIP | Retail conviction; SIP resilience in drawdowns = structural bid |
| NFO launches / thematic fund rush | Classic late-cycle retail euphoria — contrarian |
| MF cash holdings | High cash = dry powder / defensive |
| Analyst coverage initiations | Attention crowding |

**Score construction:** percentile each signal over a 2–3y lookback, then weight. Crucially, **extremes are contrarian, middles are neutral.** Model it as a U-shape: score = f(|percentile − 50|) with direction flipped at the tails. Do not linearly reward "more FII buying" — that gets you long at the top.

**Investor behaviour (internal) — the differentiator:**
Log every action you take against the system's recommendation. Then compute:
- **Disposition effect** — are you selling winners faster than losers?
- **Recency bias** — do you add after 3 green days?
- **Home bias** — India allocation vs target
- **Concentration drift** — top-5 weight over time
- **Overtrading** — turnover vs a 12-month hold benchmark
- **Chasing** — buys within 5 days of a > 8% move
- **Panic selling** — sells during VIX > 80th percentile
- **Anchoring** — holding losers "until breakeven"

This produces a **Bias Score** and specific counter-rules ("you historically add after 3 up days and underperform by 4% — require a 5-day cooling period"). No commercial product does this well. It is worth more than another indicator.

### 4.4 Market regime engine

Classify each day into one of four states. The regime selects the **weighting scheme** for all other engines.

```
risk_on        : breadth strong, VIX low, credit calm, USDINR stable
neutral        : mixed
risk_off       : breadth weak, VIX rising, FII outflow, INR weak
crisis         : VIX > 90th pct, breadth collapse, credit stress
```

Inputs:
- Breadth: % of Nifty 500 above 200DMA, advance/decline 20d, new highs − new lows
- Valuation: Nifty PE/PB percentile vs 10y; **earnings yield − 10y G-sec yield** (the single best long-horizon India valuation signal)
- Volatility: India VIX percentile, realised vol
- Liquidity: RBI repo direction, system liquidity, credit spread
- Global: US10Y, DXY, Fed path, US VIX, EM flows
- Currency: USDINR 20d momentum

**Regime → weights:**

| Horizon | Fundamental | Technical | Behavioural | Macro | Sentiment |
|---|---|---|---|---|---|
| Long (3–5y) | 55 | 10 | 5 | 20 | 10 |
| Medium (6–18m) | 35 | 25 | 15 | 15 | 10 |
| Short (1–3m) | 15 | 45 | 20 | 10 | 10 |

In `crisis`, cut all position sizes 30–50% and raise cash. In `risk_on` with valuation > 90th percentile, cap new deployment and harvest. The regime does not change *what* you own much; it changes *how much* and *how fast*.

### 4.5 Sentiment / NLP engine

**Pipeline:**

```
fetch (RSS, GDELT, Finnhub, BSE announcements)
  → dedupe (simhash / URL canonicalisation)
  → entity linking (ISIN + alias dictionary, not naive ticker match)
  → classify (FinBERT locally OR LLM with strict schema)
  → event extraction (order win, guidance cut, auditor exit, probe, capex)
  → score with time decay: w = exp(-days / 7)
  → aggregate per instrument: mean, dispersion, volume anomaly
```

**Model choice:**
- **FinBERT** (`ProsusAI/finbert` or a newer finance-tuned checkpoint) for headline tone — cheap, local, ~87% macro-F1 on clean headlines, runs on CPU at thousands/day.
- **LLM with structured output** for *event extraction* and *why*, because FinBERT cannot tell you "guidance cut" vs "cost overrun" vs "order win".
- Do **not** feed raw sentiment score into the decision engine at high weight. Headline sentiment is 74% neutral and has weak, noisy forward power. Use it for: (a) detecting abnormal news volume, (b) flagging events for human review, (c) narrative colour.

**What actually has signal:**
1. Earnings-call **tone change** quarter-over-quarter, and hedging/uncertainty language
2. **Analyst EPS revision breadth** (up revisions − down revisions)
3. **Guidance cuts** extracted from filings (hard event)
4. Sudden **news volume spike** with negative tone (early warning)
5. Social sentiment **only as a crowding/contrarian indicator** at extremes

Store every classified item with `source_url`, `published_at`, `model_version`, `confidence`. If you can't cite it, you can't use it.

### 4.6 Macro / global engine

Don't build a macro forecasting model. Build a **transmission matrix**: given a macro state, which sectors/holdings are exposed?

| Shock | Negative | Positive |
|---|---|---|
| Crude ↑ | OMCs, paints, aviation, tyres, India current account, INR | Upstream oil, IT (marginal) |
| US10Y ↑ / Fed hawkish | Long-duration growth, NBFC, real estate, gold | Banks (NIM), insurers |
| USDINR ↑ (INR weak) | Importers, foreign-debt cos | IT, pharma, exporters |
| China stimulus | — | Metals, commodities |
| US recession | IT services, export-facing | Domestic defensives |
| India rate cut | Banks (margin), borrowers | NBFC, real estate, autos |

Compute a **portfolio-level macro beta**: regress each holding's returns on `[US10Y Δ, crude Δ, USDINR Δ, Nifty Δ, VIX Δ]` over 2 years. Aggregate to portfolio. Now you can answer "if crude goes to $110, what happens to my portfolio?" with a number, not a vibe.

Also track: Fed dot plot path vs market pricing, RBI stance, 10y G-sec, credit spread, DXY, EM fund flows, geopolitical risk index (GDELT tone on war/sanctions/energy).

---

## 5. Mutual fund engine (separate from equity)

A mutual fund is not a stock. Do **not** run RSI on a fund NAV. You are evaluating a *process* and a *portfolio*, and choosing an *expense ratio*.

| Dimension | Metrics |
|---|---|
| Cost | Direct vs regular TER, exit load, stamp duty |
| Process | Manager tenure, turnover ratio, style drift vs stated mandate |
| Portfolio | Top-10 concentration, sector concentration, cap-mix drift, cash %, portfolio PE/PB vs category |
| Risk | Volatility, downside capture, max drawdown, Sortino, beta, R² |
| Skill | Alpha vs *declared benchmark*, rolling 3y/5y/10y vs category, consistency (quartile hit rate) |
| Capacity | AUM vs strategy capacity (small-cap > ₹15–20k cr is a real constraint) |
| Fit | Overlap with your existing funds (stock-level, from AMFI holdings), true diversification delta |

**Overlap engine (high value, rarely done well):**

```
For each fund pair:
  stock_overlap = Σ min(w_i^A, w_i^B)      # AMFI monthly holdings
Report:
  - pairwise overlap matrix
  - effective number of distinct stocks = 1 / Σ (portfolio_weight_j)^2
  - effective number of funds = 1 / Σ (fund_weight_k)^2
If effective_funds < 3 while holding 8 funds → you own one fund 8 times.
```

**Fund action logic:**
- Style drift for 2+ quarters → switch
- Consistent 4th-quartile over 3y with manager change → exit
- Regular plan when direct available → switch (free alpha, ~1%+/yr)
- Overlap > 60% with existing holding → redirect future SIPs, don't sell (tax)
- Fund AUM > capacity in small/mid → stop new money
- Category flow euphoria + valuation > 90th pct → pause fresh lump sums, keep SIPs

**SIP logic:** SIPs are a *behavioural* tool, not a market-timing tool. System should say "continue SIP" in almost all states, and only pause for: fund-specific deterioration, or portfolio-level liquidity need. Recommend step-up on salary events, not on dips.

---

## 6. Portfolio layer

### 6.1 XIRR — the only return number that matters

```python
# cashflow-based, per account, per asset class
def xirr(cashflows: list[tuple[date, float]]) -> float:
    ...
# cashflows: buys negative, sells/dividends positive, current value as final positive
```

Report XIRR **per position, per asset class, and total**, alongside:
- TWR (time-weighted) to separate your timing from the assets' performance
- Benchmark: Nifty 500 TRI (India equity), S&P 500 TRI in INR (US), category average (MF)
- **INR-base everything.** A US stock up 15% with INR down 5% is a different outcome.

### 6.2 Risk

- Volatility, max drawdown, current drawdown, recovery time
- Sharpe, Sortino, Calmar
- Beta vs Nifty 500 and vs S&P 500
- Concentration: top-1, top-5, HHI
- Sector/factor exposure: value, momentum, quality, size, low-vol loadings
- Correlation matrix + **portfolio diversification ratio**
- Liquidity: days-to-exit at 20% of average volume
- Currency exposure (unhedged USD %)

### 6.3 Sizing

Start with **inverse-volatility (risk parity) weights**, tilt by conviction, then apply constraints:

```
w_i ∝ (conviction_i × (1/σ_i))
constraints:
  single stock        ≤ 8%   (large cap) / 5% (mid) / 3% (small)
  single sector       ≤ 25%
  single MF           ≤ 15%
  US exposure         ≤ 25% of equity
  cash                ≥ 5% always
  illiquid (smallcap) ≤ 15%
```

**Rebalance with bands, not dates.** Act only when a weight drifts > 25% relative to target, or a score crosses an action band. This alone prevents most overtrading.

### 6.4 Tax-aware actioning (India — verify current rates each FY)

| Situation | Preferred action |
|---|---|
| Gain, holding > 12m (equity) | Sell from long-term lots first |
| Gain, holding < 12m | Defer to cross 12m if thesis allows |
| Loss, holding < 12m | Harvest to offset STCG |
| Loss, holding > 12m | Harvest to offset LTCG |
| US stocks | 24m for long-term treatment in India; foreign tax credit; **Schedule FA disclosure is mandatory** |
| Mutual fund switch | Check exit load + LTCG/STCG; direct-plan switch usually worth it |

Build a **lot-level tax optimiser**: given "reduce a holding by ₹2L", it picks the lots that minimise tax while respecting FIFO where required. Never auto-execute — output an order plan for you to review.

> The engine should show **post-tax** outcome. A "trim" that nets 8% pre-tax and 6.4% post-tax should be presented as 6.4%.

---

## 7. Decision engine — the output contract

Every instrument gets one object. This is the API of the whole system.

```json
{
  "isin": "INE000A01001",
  "name": "Example Corp",
  "as_of": "2026-11-20",
  "horizon": "long",
  "action": "HOLD",
  "conviction": 0.62,
  "scores": {
    "fundamental": 78, "technical": 61, "behavioural": 45,
    "market_regime": 58, "sentiment": 52, "macro_fit": 66,
    "composite": 66
  },
  "valuation": {
    "pe": 18.4, "sector_pe": 17.1, "own_5y_percentile": 34,
    "implied_growth_in_price": 0.11,
    "dcf_range": [1580, 1740, 1920]
  },
  "drivers": [
    "Deposit growth 14% YoY, ahead of system",
    "NIM stable at 3.5% for 3 quarters",
    "FII ownership down 180bps over 6m — supply overhang"
  ],
  "counterpoints": [
    "Unsecured retail stress still building; watch slippages",
    "Sector PE premium vs 5y average is narrowing"
  ],
  "position": {
    "current_weight": 0.092, "target_weight": 0.075,
    "suggested_delta_inr": -34000,
    "lot_plan": [{"lot_id": "L-2291", "qty": 120, "holding_days": 640, "tax": "LTCG"}]
  },
  "triggers": {
    "add_if": "closes above 1780 with delivery% > 55",
    "trim_if": "weekly close below 1620 or NIM < 3.3%",
    "exit_if": "slippage > 2.5% of book or promoter pledge > 5%"
  },
  "invalidation": "Two consecutive quarters of deposit growth < 10%",
  "citations": ["https://nseindia.com/...", "https://bseindia.com/..."]
}
```

### Action bands

| Composite | Fresh money | Existing position |
|---|---|---|
| 85–100 | Buy (full size) | Add on dips |
| 70–84 | Buy (half size) | Hold / add if underweight |
| 55–69 | Watch | Hold |
| 40–54 | Avoid | Trim if overweight |
| 0–39 | Avoid | Exit / hard trim |

Then **portfolio-fit adjustment**: a 90-score stock already at 12% weight is a "hold", not a "buy". A 52-score stock that is your only hedge is not an automatic exit.

### Rules that override scores
1. Any hard veto → action ≤ TRIM, regardless of score.
2. Data stale > 10 trading days → action = `NO_DECISION`, state why.
3. Position > cap → automatic trim candidate.
4. Tax cost > 60% of expected alpha over horizon → don't act.
5. Contradiction between long and short horizon → present both, default to long horizon for holdings.

---

## 8. The brain — OpenCode, wired (verified on this machine)

You already pay for OpenCode Go. It becomes the reasoning layer at **zero marginal cost**. I tested the bridge end-to-end on this laptop: a one-shot call to a free model returned a real answer with `cost: 0`.

### 8.1 How to call it

The desktop app runs a background service. Never hardcode the port — ask it:

```powershell
# returns {"urls":["http://127.0.0.1:28894"], ...}
& "$env:APPDATA\ai.opencode.desktop\cli\2.3.2-x64\opencode-cli.exe" api get /api/info
```

The supported batch interface is the CLI in JSON mode:

```bash
opencode run \
  --format json \
  --archived \
  --model opencode-go/hy4-flash-free \
  --session "$SESSION_ID" \
  "…prompt…"
```

- `--format json` emits NDJSON events. Concatenate every `"type":"text"` part to get the answer.
- `--archived` keeps scripted runs out of your session list.
- `--session` reuses one session per run → prompt-cache hits, much cheaper.
- Model IDs come from `opencode models`. Verified working: `opencode-go/hy4-flash-free`, `cost: 0`.

From Python: `asyncio.create_subprocess_exec`, parse NDJSON, require a `step_finish` event, and write its `cost` + `tokens` into an `llm_usage` table. You get a per-run cost ledger even when the run is free.

### 8.2 Model routing (free-first)

| Job | Model | Cost |
|---|---|---|
| Bulk extraction: filings → events, news → labels | `opencode/big-pickle`, `opencode-go/hy4-flash-free` | 0 |
| Daily score explanation, 20–40 holdings | `opencode-go/minimax-m3.1-flash` | ~₹0 |
| Weekly deep review, thesis + bear case | `opencode-go/deepseek-v4.1-flash`, `qwen3.8-flash` | pennies |
| Quarterly "argue against my whole portfolio" | `opencode-go/kimi-k3.1-pro` (escalate deliberately) | small |

Default to a free model. Escalate only when the task needs multi-step reasoning over long context. Log cost per call so you can see when a paid model actually earned its keep.

### 8.3 Prompt contract

Do not send a wall of prose. Send a **fact pack** — the decision engine's JSON — plus a fixed instruction:

```
ROLE: analyst. You may ONLY use values in FACTS.
RULES:
 - Never compute or estimate a number not present in FACTS.
 - If a field is null/missing, say "not available". Do not infer.
 - Output the provided JSON schema exactly. No markdown.
 - Every claim must cite a key path from FACTS, e.g. facts.fundamental.roe.
FACTS: <json>
TASK: <explain_score | extract_events | weekly_digest | bear_case>
```

Then validate:
1. Parse with the Pydantic schema; reject on failure.
2. Regex every number in the output; each must appear in `FACTS` or be a labelled derived value you supplied.
3. Check every citation resolves to a URL present in `FACTS`.

Fail → one retry with the specific mismatch appended. Fail twice → `narrative_status: "unavailable"` and the UI shows only the deterministic score. **A narrative must never block a decision.**

### 8.4 Caching and limits

- Cache by `sha256(fact_pack + task + model)`. Most nightly runs should hit cache.
- Re-run a narrative only on: new filing, material news, or score delta > 10.
- Poll `opencode api get /api/experimental/usage/limits` daily and log it.
- Hard guard: if month-to-date cost crosses your threshold, drop to free models only.

### 8.5 What the brain is for

Good: summarising a 40-page concall, extracting "₹400cr related-party loan", arguing the bear case, explaining a score, writing the weekly digest.

Never: choosing the action, inventing a target price, or producing a number the engine didn't compute.

**Why this split is right:** the subscription gives you a strong model but no data and no reproducibility. The durable value is the deterministic engine. The brain makes it readable and catches what you'd miss in a PDF.

---

## 9. Serving layer

**v1 — Streamlit (2–3 days of work, 80% of the value):**
1. Portfolio page: XIRR, allocation, risk, tax liability
2. Scorecard table: sortable by composite, filter by action
3. Instrument detail: score breakdown, charts, drivers/counterpoints, triggers
4. MF overlap heatmap
5. Regime banner: "RISK-OFF — deployment capped at 40%"
6. Data health footer

**v2 — FastAPI + Next.js** when you want scheduled emails, mobile access, or multi-user.

**Alerts (day 1, high value):**
- Telegram bot: score change > 10 points, trigger hit, veto triggered, data stale
- Weekly email/PDF: the digest. This is what you'll actually read.

---

## 10. Backtesting & validation

You cannot validate "is this a good stock" easily. You *can* validate "does this score rank forward returns".

**Tests:**
1. **Information Coefficient** — Spearman(score_t, forward_return_t+h) for h ∈ {1m, 3m, 6m, 12m}. Want IC > 0.03–0.05 and stable sign. Report IC decay.
2. **Decile spread** — top-decile minus bottom-decile forward return, sector-neutral.
3. **Action-label hit rate** — for each historical `BUY`, what fraction beat the benchmark over the horizon, after costs and tax?
4. **Walk-forward only.** Train/lookback on data up to T, evaluate T→T+h. No k-fold shuffling of time series. Ever.
5. **Regime-conditional performance** — does the score work in risk-off too, or only in bull markets?
6. **Cost realism** — India: brokerage + STT + exchange + GST + stamp + slippage (~0.3–0.6% round trip for liquid midcaps, worse for smallcaps). Add tax. Most "alpha" dies here.

**Guardrails against self-deception:**
- Surviving-universe bias: include delisted/merged names
- Look-ahead: assert `max(known_at) <= decision_date` in every feature query
- Multiple testing: if you try 200 indicators, 10 will look great by chance. Pre-register the hypothesis; use Bonferroni or a holdout you never touch
- Paper-decision log: run the system live for 3 months before trusting it with real money changes

**The honest expectation:** a well-built multi-factor system gets IC ~0.03–0.06 on 3–12m horizons. That is genuinely useful for *ranking and risk control*, and it is *not* a money printer. The bigger wins come from: lower costs, better tax handling, avoiding blowups, and not panic-selling.

---

## 11. Tech stack (₹0)

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Ecosystem |
| Env | `uv` | Fast, lockfile-native |
| Dataframes | Polars (primary), pandas (interop) | Polars for pipelines, pandas for libraries |
| Warehouse | **DuckDB + Parquet** | Zero-ops, portable, fast |
| App state | **SQLite (WAL)** | No server, no cost. Postgres only if multi-user |
| Validation | Pydantic v2 | Schemas at every boundary |
| HTTP | httpx + tenacity | Retry/backoff built in |
| Scheduling | **Windows Task Scheduler** → `sm daily`, `sm weekly` | Already on the machine |
| Indicators | `pandas-ta` / hand-rolled | Own the formulas |
| NLP | `transformers` + FinBERT (CPU) | Local, free |
| Backtest | `vectorbt` (sweeps) + `bt` (allocation) | Right tool per job |
| Metrics | `quantstats` + custom | Tearsheets |
| Brain | **OpenCode CLI/HTTP API** | Already paid for |
| UI v1 | **Streamlit** (localhost) | Fastest path |
| UI v2 | Next.js (optional, later) | Only if you need it |
| Alerts | Telegram bot (free) / Windows toast | Signal-to-noise |
| Tests | pytest + `hypothesis` | XBRL parsers need property tests |
| Deploy | **This laptop** (Docker optional) | No VPS |
| CI | GitHub Actions free tier (optional) | Lint + test |

**Explicitly avoid:** Kafka, Spark, Kubernetes, microservices, a cloud warehouse, a paid data API, a vector DB, fine-tuning an LLM.

---

## 12. Repository layout

```
stock-market/
├── pyproject.toml
├── .env.example
├── docs/BLUEPRINT.md
├── data/{raw,curated}/          # git-ignored
├── src/sm/
│   ├── cli.py                   # `sm ingest | score | report | digest`
│   ├── config.py                # pydantic-settings
│   ├── db.py                    # duckdb + sqlite handles
│   ├── logging.py
│   ├── connectors/
│   │   ├── nse.py               # bhavcopy, quotes, option chain, OI
│   │   ├── bse.py
│   │   ├── amfi.py              # NAVAll.txt parser
│   │   ├── edgar.py             # companyfacts, form 4, 13F
│   │   ├── yahoo.py             # prices w/ validation
│   │   ├── fred.py
│   │   ├── news.py              # RSS + GDELT + Finnhub
│   │   └── broker.py            # Kite/Upstox/Angel adapter
│   ├── ingest/
│   │   ├── prices.py  fundamentals.py  mf.py
│   │   ├── flows.py   macro.py         news.py
│   │   └── quality.py           # the gate in §3.4
│   ├── features/
│   │   ├── technical.py  fundamental.py  behavioural.py
│   │   ├── regime.py     sentiment.py    macro.py
│   │   └── normalize.py         # sector z-scores, percentile
│   ├── scoring/{composite.py,rules.py,vetoes.py}
│   ├── portfolio/{xirr.py,risk.py,overlap.py,sizing.py,tax.py}
│   ├── decision/{engine.py,schema.py,explain.py}
│   ├── brain/{client.py,narrator.py,guardrails.py}   # OpenCode bridge
│   ├── ui/app.py
│   └── backtest/{harness.py,ic.py,metrics.py}
└── tests/
```

---

## 13. Roadmap

| Phase | Weeks | Deliverable | Why first |
|---|---|---|---|
| **0. Foundation** | 1 | Repo, config/secrets, DuckDB schema, NSE + AMFI + yfinance connectors, data-quality gate | Everything depends on clean prices |
| **1. Portfolio X-Ray** | 2–3 | Import broker CSV + MF CAS; lot-level positions; XIRR; allocation; risk; tax liability | Immediately useful, zero modelling risk, validates your data |
| **2. Fundamentals + Technicals** | 3–5 | XBRL/EDGAR parsers, ratio engine, sector-relative scores, technical suite, scorecard UI | Core of the product |
| **3. Flows + Regime** | 2–3 | FII/DII, PCR, VIX, breadth, valuation percentile, regime weights | Turns scores into *timing-aware* scores |
| **4. Sentiment + Events** | 2–3 | News pipeline, FinBERT, event extraction, analyst revisions | Adds the "why now" |
| **5. Decision Engine + Narrator** | 2 | Vetoes, action bands, sizing, LLM write-up with grounding check | The actual answer |
| **6. Validation** | 2 | IC, decile spread, walk-forward, paper log | Proof it isn't noise |
| **7. US + MF depth** | 2–3 | EDGAR fundamentals, overlap engine, MF scorecard | Completes the mandate |
| **8. Automation** | 1 | Windows Task Scheduler, Telegram alerts, weekly digest | Makes it a system, not a notebook |
| **9. Behavioural ledger** | ongoing | Log decisions vs recommendations, bias metrics | Compounds in value over years |

**Realistic MVP: 4–5 weeks part-time to Phase 2.** That already answers "what do I own, what's it worth, what's risky, and which holdings are fundamentally weak."

### Cost

| Item | Monthly |
|---|---|
| Market data (NSE, AMFI, EDGAR, FRED, GDELT, RSS) | ₹0 |
| Storage and compute (this laptop) | ₹0 |
| Brain (OpenCode Go — already subscribed) | ₹0 marginal |
| Hosting | ₹0 (localhost) |
| **Total** | **₹0** |

The only real cost is time, plus electricity. The single thing worth paying for *later*, if free sources start breaking, is one data API (~$20/mo). Treat that as contingency, not part of the plan.

---

## 14. Compliance (read before you share a single screenshot)

- **Personal use of your own analysis is not regulated advice.** Building a tool for yourself is fine.
- **Giving advice or research to others — even free, even in a WhatsApp group — can require SEBI Research Analyst registration.** Publishing stock recommendations, target prices, or "buy/sell" calls to others is the trigger. Do not turn this into a product without checking.
- **Mutual fund distribution** requires AMFI ARN. **Investment advice** requires SEBI IA registration.
- Scraping: NSE/BSE/AMFI have terms of use. Personal, rate-limited, cached access is the norm; redistribution is not. Don't republish their data.
- Keep a disclaimer on any output: *"Personal analysis tool. Not investment advice. Verify all data independently."*
- If you later want to share: get the registration, or keep it strictly private.

I am not a lawyer — confirm with a securities lawyer before any public/commercial use.

---

## 15. Failure modes to design against

| Failure | Mitigation |
|---|---|
| Look-ahead bias | `known_at` joins, asserted in code |
| Survivorship bias | Point-in-time universe incl. delisted |
| Unadjusted splits | Corporate-action table applied before every calc |
| Silent stale data | Freshness check + visible banner + `NO_DECISION` action |
| LLM hallucinated numbers | Numeric grounding check, reject & regenerate |
| Overfitting | Pre-registered hypotheses, holdout set, walk-forward |
| Overtrading | Rebalance bands, cooling-off rules, turnover budget |
| Tax blindness | Lot-level post-tax action plans |
| Ticker/ISIN drift | ISIN as primary key, symbol history table |
| Currency confusion | Everything in INR base, explicit FX series |
| Scope creep | Ship Phase 1 before writing a single sentiment model |
| Trusting the score | Paper-decision log for 3 months before acting |

---

## 16. What "good" looks like — a weekly output

A useful weekly note is specific, sized, tax-aware, falsifiable, and honest about
uncertainty. It should show:

- the regime, breadth and volatility context, with the measurement window;
- portfolio XIRR next to a named benchmark, over a stated period;
- concentration, currency exposure and any unhedged risk;
- an "act now" list where every item names the trigger and the invalidation;
- a "watch" list kept separate from actions;
- macro transmission with a stated beta and horizon;
- data-health gaps such as missing NAVs, stale filings or unscored names.

No portfolio values are printed in this document: real output depends on the
local warehouse and the user's own holdings. The tool never emits an action
label unless a component has validated out of sample.

---

## 17. Immediate next step

Build **Phase 0 + Phase 1**:

1. `uv init`, project skeleton, config, DuckDB schema
2. NSE bhavcopy + AMFI NAV + yfinance connectors with raw snapshots
3. Broker CSV + MF CAS importer → lot-level positions
4. XIRR, allocation, risk, overlap, tax-liability dashboard
5. Data-quality gate with a visible health panel

You will have a working portfolio X-ray in ~1 week, and a foundation that every later engine plugs into.
