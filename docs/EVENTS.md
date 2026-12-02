# Historical events and market reaction

**Status:** Phases 1 and 2 built and tested. Phase 3+ not started.
**Goal:** a dated event log plus a reaction engine that answers "when this kind
of thing happened before, what did the market actually do?"

> **Data note:** this document contains no personal portfolio data. Examples use
> placeholder symbols. Counts and results depend on your own warehouse; rerun
> the commands locally to reproduce them.

This is a **base-rate** tool, not a prediction tool. It is held to the same rule
as the rest of the system: no number without a stated sample and no claim that
survives only because the statistics were done carelessly.

---

## 1. What already exists

| Piece | Where | Reusable? |
|---|---|---|
| Dated macro events (FOMC, MPC, flows, China, climate) | `macro_events` | yes, as an event source |
| Scheduled future decisions | `macro_events.event_type = 'scheduled_decision'` | yes, as a calendar |
| Policy events with tickers | `policy_events` | yes, stock-level study |
| 5 years of Nifty / India VIX | `prices_history` | yes, index studies |
| 3 years of stock prices | `prices_history` | yes, with the window limit below |
| Forward-return event study | `backtest/exposure_validation.py` | partially — it uses **raw** return, not abnormal return |

The existing study measures `stance → forward return`. That is adequate for
"sector X outperformed after supportive news" but wrong for market-wide events,
because on an RBI day every stock moves together. The new dimension needs
**abnormal** return: stock return minus what the market model predicted.

---

## 2. Proof of concept (run on current data)

Entry is the **first close strictly after** the event date, so an announcement
made after the bell is not credited with that day's move.

### Index reaction

| Events | Window | Mean | Median | % up | t |
|---|---|---|---|---|---|
| RBI MPC (17) | day 0 | +0.12% | −0.04% | 47% | +0.58 |
| RBI MPC (17) | +5d | +0.76% | +0.26% | 65% | +1.51 |
| RBI MPC (17) | +20d | +1.15% | +0.84% | 65% | +0.98 |
| FOMC (23) | day 0 | +0.05% | +0.29% | 57% | +0.31 |
| FOMC (23) | +5d | +0.38% | +0.09% | 52% | +0.75 |
| FOMC (23) | +20d | +1.15% | +0.90% | 61% | +1.60 |
| **Unconditional Nifty** | +20d | **+0.66%** | | 57% | |

**Reading:** neither central bank produces a distinguishable event-day move.
The +20d figures look positive but sit close to the unconditional drift, and
none is significant. That is the honest answer, and it is useful: it stops us
from building a "trade the Fed" rule.

### Stock reaction after policy events

193 symbol-linked policy events, 144 usable, 20-day abnormal return vs Nifty:

| Method | n | Mean | t |
|---|---|---|---|
| Pooled rows (wrong) | 144 | **−1.97%** | **−2.86** |
| Per-symbol first, then test (correct) | 50 | **−1.30%** | **−1.38** |

**This is the single most important lesson for the design.** Pooling every
event row pretends that ten SYMBOL events are ten independent observations. They
are not. Average each stock first and the "significance" disappears. Any event
engine we build must be cluster-robust by default, or it will manufacture
findings exactly like this one.

Directionally, policy-announcement stocks did underperform — consistent with
"buy the rumour, sell the news" — but on 50 names we cannot separate that from
noise. The tool should say exactly that.

---

## 3. Method we should implement

1. **Estimation window:** 120 trading days ending 10 days before the event,
   market model `r_i = α + β·r_m + ε`.
2. **Event window:** `[0,+1]` by default (short windows maximise power), with
   `[−1,+1]`, `[0,+5]`, `[0,+20]` available for slow-diffusing events.
3. **Abnormal return:** `AR = r_i − (α + β·r_m)`; `CAR` = sum over the window.
4. **Statistics:**
   - cross-sectional t on CAR (the default);
   - **BMP** (Boehmer–Musumeci–Poulsen) when the event itself raises variance;
   - **Kolari–Pynnönen** adjustment when events cluster on the same date;
   - per-symbol clustering as a minimum bar, as in the POC.
5. **Confounding control:** drop any event whose symbol has another event within
   ±5 trading days, or report it flagged.
6. **Always show the unconditional drift** for the same horizon next to the
   event result.

Verdict vocabulary, fixed and printed with every study:

- `insufficient sample` — fewer than 20 independent units
- `no distinguishable effect` — CI spans zero
- `suggestive` — positive and t > 2 after clustering
- `robust in this sample` — survives BMP/Kolari–Pynnönen and half-sample split

No study may print "predicts". Ever.

---

## 4. Data sources (all free)

### Verified working from this machine

| Source | Endpoint | Sample | Use |
|---|---|---|---|
| NSE corporate announcements | `api/corporate-announcements?index=equities&from_date&to_date&symbol` | EXAMPLE 25 rows / 2 months; market 1,518 rows / 5 days | company events |
| NSE event calendar | `api/event-calendar?index=equities&from_date&to_date` | 29 rows / Dec 2026 | upcoming board meetings |
| NSE corporate actions | `api/corporates-corporateActions?...` | 186 rows / 2 months | dividends, splits, bonus |
| Existing `macro_events` | local | MPC 17, FOMC 23, scheduled to 2027 | macro calendar |

Market-wide announcements are heavy (~300/day). Ingest **per symbol on demand**
and by date range, not the whole market by default.

### Available but not yet used

- **GDELT 2.0** — free, events back to 1979, CAMEO-coded, with tone. Good for
  geopolitical events (wars, sanctions, elections). Must timestamp on
  `DATEADDED`, not the event date, or the study sees news before publication.
- **RBI and Fed calendars** — already partially in `macro_events`.
- **Union Budget / election result dates** — a small curated list, best imported
  as a CSV (no reliable machine-readable feed).

### Hard limits

- **Stock prices cover 3 years**, so company-level studies only work for events
  after ~Dec 2023. Index studies reach back to Nov 2021 (5 years).
- **Survivorship:** the universe is today's constituents. Delisted or excluded
  names are absent, which biases long-horizon studies.
- **Announcement timing:** the feed gives a timestamp, but we do not yet model
  pre-market vs post-market, so the conservative "first close after" entry stays.
- **Overlapping events** are the norm, not the exception. Clustering is not an
  edge case here.

---

## 5. Schema

```sql
CREATE TABLE events (
  event_id    VARCHAR PRIMARY KEY,   -- type|symbol|date|hash
  event_date  DATE NOT NULL,
  known_at    DATE,                  -- when it became public (point in time)
  scope       VARCHAR,               -- market | sector | symbol
  market      VARCHAR,               -- IN | US | GLOBAL
  symbol      VARCHAR,
  sector      VARCHAR,
  category    VARCHAR,               -- monetary_policy | budget | election | war |
                                     -- earnings | order | regulation | corporate
  event_type  VARCHAR,               -- mpc_decision | result | dividend | ...
  title       VARCHAR,
  detail      VARCHAR,
  expectation VARCHAR,               -- optional: beat | miss | inline | unknown
  source      VARCHAR,
  source_url  VARCHAR,
  cluster_key VARCHAR                -- same-day theme, for clustering tests
);

CREATE TABLE event_reactions (
  event_id        VARCHAR,
  symbol          VARCHAR,           -- '^NSEI' or a stock
  window_days     INTEGER,
  raw_return      DOUBLE,
  benchmark_return DOUBLE,
  expected_return DOUBLE,            -- from the market model
  car             DOUBLE,            -- abnormal
  z               DOUBLE,
  computed_at     TIMESTAMP,
  PRIMARY KEY (event_id, symbol, window_days)
);

CREATE TABLE event_studies (
  run_at      TIMESTAMP DEFAULT current_timestamp,
  category    VARCHAR,
  event_type  VARCHAR,
  window_days INTEGER,
  events      INTEGER,
  units       INTEGER,               -- independent symbols/dates
  mean_car    DOUBLE,
  median_car  DOUBLE,
  hit_rate    DOUBLE,
  t_cross     DOUBLE,
  t_bmp       DOUBLE,
  t_cluster   DOUBLE,
  verdict     VARCHAR
);
```

`macro_events` stays as the macro feed. A view unions it into `events` so one
engine can study both.

---

## 6. Engine

`src/sm/research/events.py`

```
load_series(symbol) -> pd.Series
market_model(series, benchmark, event_date, estimation=120) -> (alpha, beta, sigma)
abnormal(series, benchmark, event_date, window) -> {ar[], car, z}
study(category=None, event_type=None, window=1, market='IN') -> study dict
reaction(event_id) -> per-symbol table
upcoming(days=60) -> calendar rows
```

Rules enforced in code:

- refuse a study with fewer than 20 independent units;
- always compute the cluster-robust t;
- always attach the unconditional benchmark drift;
- flag any event with a confounding event within ±5 days;
- store the study so results are reproducible and dated.

## 7. CLI

```
sm events --days 30                 # what happened
sm events --upcoming 60             # what is scheduled (we have dates to 2027)
sm event-study --category monetary_policy --window 1
sm event-study --type result --window 5
sm react SYMBOL --window 20            # this stock's own history around event types
sm history SYMBOL                      # timeline: events + reaction
sm ingest announcements --symbol SYMBOL --days 180
sm ingest announcements-universe --index "NIFTY 500" --days 365
sm ingest event-calendar --days 60
```

## 8. UI

A "History" tab in the dashboard: event timeline for a selected symbol, with
the reaction annotated on the price chart, plus the study table with its verdict
and sample size. Never a bare arrow.

---

## 9. Phased plan

| Phase | Work | Effort | Value |
|---|---|---|---|
| 0 | POC (done) | — | proves feasibility, already found the clustering trap |
| 1 | schema + market model + CAR + cluster-robust study + `sm events` / `sm event-study` over existing `macro_events` and `policy_events` | ~half day | **built** |
| 2 | NSE announcements + event calendar ingestion, `sm react`, `sm history` | ~1 day | **built** |
| 3 | fold `macro_events` into the unified view; add upcoming-events section to the digest | ~2 hours | **built** |
| 4 | GDELT geopolitical events (CAMEO), with `DATEADDED` timestamps | ~1 day | **blocked** — see 9b |
| 5 | dashboard History tab with annotated charts | ~half day | **built** |

## 9a. What was built

- `src/sm/research/events.py` — market model, CAR, cluster-robust t, BMP (only
  when each unit is one event), confounding flags, half-sample stability,
  outlier drop at |CAR| > 200%, study persistence.
- `src/sm/connectors/nse_events.py` — announcements and board-meeting calendar.
- CLI: `sm ingest events`, `sm ingest announcements`, `sm ingest event-calendar`,
  `sm events`, `sm event-study`, `sm react`, `sm history`.
- 9 tests in `tests/test_events.py`.

### Verified numbers at build time
| Study | Result |
|---|---|
| RBI MPC, 1d | 17 units, −0.01%, t −0.04, `insufficient sample` |
| Policy, 20d, confounded excluded (default) | 42 units, **−1.97%**, cluster t **−1.47**, `no distinguishable effect` |
| Policy, 20d, confounded included | 46 units, −3.25%, t −2.65, would have looked "robust" |

The last two lines are the reason confounding is excluded **by default**: the
apparent effect is produced by overlapping events for the same handful of
stocks, not by policy news.

### Fixes found while building

- A −120% CAR from a split artifact; extreme reactions are now dropped and
  counted.
- BMP applied to overlapping rows inflated significance (t −4.40); it is now
  reported only when every unit is a single event.
- Duplicate symbol dates in `prices_history` broke alignment; the loader
  deduplicates.
- The same real event arrives twice (policy row + NSE announcement); `react`
  and `history` collapse to one per date, keeping the more specific category.

### 9b. Phase 4 status: GDELT blocked, CSV path instead

GDELT's DOC 2.0 API returned **HTTP 429** on every attempt from this network,
including a single request after a 20-second pause and with a browser
User-Agent. The response asks for one request every five seconds; we were well
inside that and still refused, so the block is at the network level, not a
burst. Building an ingestion path that cannot run would be dead code.

What replaced it, and works now:

- `sm event-add --date 2026-12-04 --title "RBI MPC decision" --category rates \
  --event-type mpc_decision`
- `sm import events FILE.csv` with columns
  `event_date,category,event_type,title,symbol,market,detail,source_url`
- A seed file at `data/seed/events.csv` with four real market-wide events
  (2024 election result, two budgets, May 2025 conflict).

If GDELT becomes reachable, the ingestion belongs in
`src/sm/connectors/gdelt.py` and should timestamp on `DATEADDED`.

## 10. What this will not do

- It will not tell you what will happen after the next event.
- It will not rescue a small sample; 17 MPC meetings is 17.
- It will not fix survivorship or the 3-year stock history.
- It will not produce a signal unless the effect survives clustering, BMP, the
  unconditional-drift comparison, and a half-sample split.
