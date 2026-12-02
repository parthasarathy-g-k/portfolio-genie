# Macro, policy and geopolitics — deep research prompt pack

Companion to [`RESEARCH_PROMPT.md`](RESEARCH_PROMPT.md). That pack covers
India-specific company disclosure. This one covers the **top-down layer** that
moves whole sectors: rates, bonds, flows, China, decision-makers, technology
policy, crypto, commodities and climate.

Run the blocks in a deep-research tool (Perplexity, Gemini, ChatGPT Deep
Research, Grok). Each block returns one CSV that imports with
`sm import research`.

**Do not research these — they are already automated:**

- Prices, NAVs, financial statements, XBRL.
- US congressional trades (free API).
- US federal contracts and grants (USAspending).
- Raw FII/DII cash numbers (NSE endpoint, accumulated daily by `sm ingest flows`).

What we need is the **context, causality and forward calendar** that no free API
publishes cleanly.

---

## Rules for every block

1. **CSV only.** No markdown tables, no commentary inside the file.
2. **One row per event or data point.** Do not merge a decision and its effect.
3. **Every row needs a source URL.** Primary sources first: central bank, finance
   ministry, regulator, exchange, official statistic, company filing. News only
   when no primary source exists.
4. **Never estimate or recall a level from memory.** Every rate, yield, flow and
   price must be fetched **as of the stated date** and cited. If the number is
   not published, write `NA`.
5. Dates as `YYYY-MM-DD`. Numbers plain: no commas, `%`, `₹`, `$` or `bn`.
6. Use the exact taxonomy below. Do not invent new `dimension` values — they are
   enforced. `event_type`, `unit` and `stance` may use richer labels than the
   preferred set below; the importer normalises common unit synonyms (`percent`
   → `pct`, `inr_crore` → `inr_cr`) and preserves the rest.
7. **Point-in-time discipline.** A row dated 2025-06-01 must contain what was
   known then, not a later revision. If a series was revised, add a new row.
8. Deduplicate. If two sources report the same event, keep the stronger source.
9. If the answer is too long, send one block at a time.

### CSV contract

```csv
kind,dimension,country,series,event_date,event_type,value,unit,stance,symbol,theme,note,source_url
```

| column | allowed values |
|---|---|
| `kind` | `macro` |
| `dimension` | `rates` · `bonds` · `flows` · `china` · `policymaker` · `tech` · `crypto` · `commodities` · `climate` |
| `country` | `US` · `IN` · `CN` · `EU` · `JP` · `GLOBAL` |
| `series` | stable snake_case metric or key, e.g. `FED_FUNDS_UPPER`, `RBI_REPO`, `US10Y`, `IN10Y`, `FII_NET_CASH`, `CHINA_IMPORT_SHARE_ELECTRONICS` |
| `event_type` | preferred: `decision` · `level` · `change` · `stance` · `speech` · `appointment` · `deal` · `risk` · `forecast`; richer labels such as `release`, `observation`, `flow`, `policy_action`, `announced`, `disbursed`, `scheduled_decision`, `budget`, `election`, `term` are accepted |
| `value` | numeric, or `NA` |
| `unit` | preferred: `pct` · `bps` · `usd_bn` · `inr_cr` · `index` · `share_pct` · `count` · `NA`; other published units are preserved |
| `stance` | preferred: `supportive` · `restrictive` · `neutral` · `escalating` · `easing` · `NA`; richer labels such as `hold`, `inflow`, `outflow`, `bullish`, `bearish`, `hawkish`, `dovish`, `india_tailwind`, `india_headwind`, `net_long`, `net_short`, `mixed` are accepted |
| `symbol` | optional NSE or US ticker with a direct read-through |
| `theme` | short label, e.g. `Rates`, `China+1`, `Rare earths`, `AI policy`, `Crypto`, `Climate` |
| `note` | one factual line: what happened and why it matters |
| `source_url` | one URL |

A `series` must mean the same thing every time. Keep a fixed vocabulary per
block; the examples in each block are the vocabulary to reuse.

---

## Block 1 — `rates.csv`

Fed and RBI policy rates, the expected path, liquidity and the real-rate gap.

Key series:

- `FED_FUNDS_UPPER`, `FED_FUNDS_LOWER` — target range.
- `FOMC_DOT_MEDIAN_2026`, `FOMC_DOT_MEDIAN_2027` — SEP median.
- `US_CPI_YOY`, `US_CORE_PCE_YOY`, `US_UNEMPLOYMENT`, `US_PAYROLLS_3M_AVG` — the
  data the Fed reacts to.
- `RBI_REPO`, `RBI_SDF`, `RBI_MSF`, `RBI_CRR`, `RBI_REVERSE_REPO` — policy corridor.
- `IN_CPI_YOY`, `IN_CORE_CPI_YOY`, `IN_IIP_YOY`, `IN_GST_COLLECTION` — RBI reaction
  function.
- `IN_REAL_REPO` — repo minus CPI. Compute it, do not recall it.
- `US_IN_REAL_RATE_GAP` — US real policy rate minus India's.
- `FED_QT_PACE`, `RBI_LIQUIDITY_NET` — balance-sheet direction.

**Prompt:**

> Build a dated event table of **Federal Reserve and RBI policy decisions and the
> data that drove them**, from **1 January 2024 to today**, plus every scheduled
> FOMC and MPC meeting in the **next 12 months**. For each decision give the new
> rate, the change in basis points, the vote split, and the stance. For each
> scheduled meeting give the date and the market-implied probability of a cut,
> hold or hike **as of today**, citing the futures or OIS source. Add the latest
> CPI, core inflation, unemployment and real policy rate for both countries,
> calculated from the cited inputs. Use federalreserve.gov, rbi.org.in,
> cmegroup.com, Bloomberg/Reuters for the implied path, and the official
> statistical releases. Output only the CSV contract above. One row per decision,
> data release, forecast or scheduled meeting.

---

## Block 2 — `bonds.csv`

What the bond market is pricing in both countries: level, curve, term premium,
foreign ownership, supply and credit.

Key series:

- `US2Y`, `US10Y`, `US30Y`, `US_2S10S`, `US_10Y_REAL`, `US_TERM_PREMIUM`.
- `IN10Y`, `IN_5Y`, `IN_1Y`, `IN_TERM_PREMIUM`, `IN_STATE_SPREAD_10Y`.
- `US_IG_SPREAD`, `US_HY_SPREAD`, `IN_AAA_SPREAD_10Y`.
- `US_TREASURY_NET_ISSUANCE`, `IN_G_SEC_BORROWING`, `IN_G_SEC_FOREIGN_HOLDING`.
- `IN_BOND_INDEX_FLOW` — JPMorgan EM index inclusion and similar.
- `US_DEBT_CEILING_HEADROOM`, `IN_FISCAL_DEFICIT_PCT_GDP`.

**Prompt:**

> Build a dated table of **US Treasury and Indian government bond market
> conditions**, from **1 January 2024 to today**. For each date record the 2-year,
> 10-year and 30-year yield where available, the 2s10s slope in basis points, the
> 10-year real yield, and the term premium, using treasury.gov, RBI, CCIL and
> FRED. Add corporate credit spreads for US IG/HY and Indian AAA. Add supply:
> Treasury net issuance, India's gross G-sec borrowing calendar, and foreign
> ownership of Indian G-secs including the JPMorgan EM index inclusion. Add the
> latest fiscal deficit as a share of GDP for both countries. State whether the
> move is driven by growth, inflation, supply or risk sentiment in the note. Do
> not recall yields from memory: fetch each as of the cited date. Output only the
> CSV contract.

---

## Block 3 — `flows.csv`

FII/FPI and DII behaviour beyond the daily cash number: sectors, ownership,
primary market, and what foreign investors are saying.

Key series:

- `FII_NET_CASH`, `FII_NET_INDEX_FUT`, `FII_NET_STOCK_FUT`, `FII_NET_OPTIONS`.
- `FII_NET_PRIMARY`, `FII_NET_DEBT`, `FII_AUC`, `FII_OWNERSHIP_NSE200`.
- `DII_NET_CASH`, `DII_SIP_INFLOW`, `DII_INSURANCE_PREMIUM`, `DII_PENSION_NPS`.
- `FII_SECTOR_NET_<SECTOR>` — e.g. `FII_SECTOR_NET_IT`, `..._FMCG`, `..._FINANCIALS`.
- `MF_EQUITY_NET_INFLOW`, `MF_SIP_CONTRIBUTION`, `MF_CASH_LEVEL`.
- `FPI_INDIA_ALLOCATION_EM_FUND` — overweight/underweight vs benchmark.

**Prompt:**

> Build a dated table of **foreign and domestic institutional flows into Indian
> equities and debt**, from **1 January 2024 to today**, monthly where daily is
> not published. Use NSDL/CDSL FPI data, NSE, SEBI, AMFI and RBI. Include FII cash,
> index futures, stock futures, primary-market and debt flows; DII cash, SIP
> contributions, insurance and NPS inflows; and FII sector allocation where
> disclosed. Add the aggregate FPI ownership of NSE 200 and the latest EM-fund
> India overweight/underweight from a named source. For each row state the driver
> in the note: valuation, earnings, currency, index inclusion, geopolitics or
> domestic flows. One row per month or event. Output only the CSV contract.

---

## Block 4 — `china.csv`

China concentration and the direction of the shift. This is the most important
block for Indian manufacturing, electronics, solar, APIs, rare earths and defence.

Key series:

- `CHINA_IMPORT_SHARE_<SECTOR>` — India's import share from China by sector:
  electronics, APIs, solar cells, rare earths, machinery, auto components.
- `INDIA_US_IMPORT_SHARE_<SECTOR>` — the US side of the same shift.
- `CHINA_EXPORT_CONTROL_<MINERAL>` — gallium, germanium, graphite, antimony,
  rare earths, magnets.
- `CHINA_CAPEX_<SECTOR>` — semis, EVs, batteries, AI, biotech, shipbuilding.
- `CHINA_PPI`, `CHINA_EXPORT_YOY`, `CHINA_PROPERTY_INVESTMENT_YOY`.
- `CHINA_POLICY_RATE`, `CHINA_RRR`, `CHINA_FX_FIX`.
- `CHINA_PLUS_ONE_DEAL` — named supply-chain relocation with a listed beneficiary.
- `TARIFF_RATE_<COUNTRY>_<PRODUCT>` — US/India/EU tariff actions.

**Prompt:**

> Build a dated table on **China's manufacturing concentration and the global
> supply-chain shift**, from **1 January 2024 to today**. Quantify India's and the
> US's import dependence on China by sector (electronics, APIs, solar, rare
> earths, machinery, auto components, defence inputs), using UN Comtrade, DGCI&S,
> USITC and national statistics. Record every Chinese export control on critical
> minerals and magnets, every US/India/EU tariff or subsidy response, and every
> named China+1 relocation with a listed beneficiary. Add the direction of
> China's own industrial policy: semiconductors, EVs, batteries, AI, biotech and
> shipbuilding, with announced capex or output targets. Add China PPI, exports and
> property investment as demand signals. For each row say whether it is a
> **tailwind or headwind for India** in the note. Output only the CSV contract.

---

## Block 5 — `policymakers.csv`

Live positions of the people who set the rules, and where they are heading.
This is a statement tracker, not a prediction market.

Key series:

- `FED_CHAIR_STANCE`, `FED_VICE_CHAIR_STANCE`, `FOMC_VOTER_STANCE_<NAME>`.
- `US_TREASURY_SECRETARY_STANCE`, `USTR_STANCE`, `NEC_DIRECTOR_STANCE`.
- `RBI_GOVERNOR_STANCE`, `RBI_DEPUTY_GOVERNOR_STANCE_<NAME>`.
- `INDIA_FINANCE_MINISTER_STANCE`, `INDIA_PMO_STANCE`, `SEBI_CHAIR_STANCE`.
- `INDIA_ELECTION_CALENDAR`, `US_ELECTION_CALENDAR`, `US_FED_CHAIR_TERM_END`.
- `APPOINTMENT_<ROLE>`, `RESIGNATION_<ROLE>`.
- `TRADE_DEAL_<PAIR>`, `SANCTION_<COUNTRY>`.

**Prompt:**

> Track the **live public positions and forward path of the decision-makers who
> matter for Indian and US markets**, from **1 January 2024 to today**. Cover the
> Fed chair and voting members, the US Treasury Secretary, USTR and NEC; the RBI
> Governor and deputies, the Finance Minister, the PMO's economic team and the
> SEBI chair. For each person record their latest material statement or action
> with a date, a direct quote or paraphrase, and a `stance` of supportive,
> restrictive, neutral, escalating or easing. Add term ends, known succession
> races, election calendars and confirmed appointments. Use official speeches,
> testimony, press conferences and regulator releases; news only as a fallback.
> Do **not** infer trades or private views. Output only the CSV contract, one row
> per statement, appointment or calendar event.

---

## Block 6 — `tech.csv`

The government's actual stance and money behind future technologies — including
the niches that are under-covered.

Key series:

- `IN_SPACE_BUDGET`, `IN_SPACE_MISSION_<NAME>`, `IN_SPACE_PRIVATISATION`,
  `IN_LAUNCH_MARKET_SHARE`.
- `US_NASA_BUDGET`, `US_SPACE_FORCE_BUDGET`, `ARTEMIS_MILESTONE`.
- `IN_AI_MISSION_FUNDING`, `IN_AI_GPU_CAPACITY`, `IN_AI_REGULATION`,
  `US_AI_EXEC_ORDER`, `EU_AI_ACT_MILESTONE`.
- `IN_SEMICON_FAB_<NAME>`, `IN_SEMICON_FUNDING`, `US_CHIPS_ACT_AWARD`.
- `IN_QUANTUM_MISSION`, `IN_BIOTECH_FUNDING`, `IN_DRONE_PLI`, `IN_6G_MISSION`,
  `IN_ROBOTICS_POLICY`, `IN_FUSION_FUNDING`, `IN_CRITICAL_MINERALS_MISSION`,
  `IN_DEEP_SEA_MISSION`, `IN_HYPERSONICS`.
- `DEFENCE_INDIGENISATION_LIST_<N>`, `DEFENCE_EXPORT_TARGET`.
- `LISTING_REFORM`, `DEEP_TECH_FUND`, `SOVEREIGN_FUND_ALLOCATION`.

**Prompt:**

> Build a dated table of **government policy, funding and named milestones in
> future technologies** for India and the US, from **1 January 2024 to today**.
> Cover space, AI, semiconductors, quantum, biotech, drones, 6G, robotics,
> fusion, critical minerals, deep-sea and hypersonics, plus defence
> indigenisation. For each row give the announced amount, the implementing agency,
> the date, and the listed companies named or most directly exposed. Include the
> under-covered niches, not just AI and semis. Distinguish **announced** from
> **disbursed** and say which in the note. Use PIB, ministry budget documents,
> NASA, DoD, White House, EU and company filings. Output only the CSV contract,
> one row per policy, budget line, award or milestone.

---

## Block 7 — `crypto.csv`

Crypto's influence on regulated markets: rules, tax, ETF flows, stablecoins and
listed proxies.

Key series:

- `IN_CRYPTO_TAX_RATE`, `IN_CRYPTO_TDS`, `IN_CRYPTO_LEGAL_STATUS`,
  `IN_CRYPTO_BILL_STATUS`.
- `US_CRYPTO_BILL_STATUS`, `US_SEC_ENFORCEMENT_<CASE>`, `US_STABLECOIN_LAW`.
- `BTC_ETF_NET_FLOW`, `ETH_ETF_NET_FLOW`, `GLOBAL_CRYPTO_AUM`.
- `STABLECOIN_SUPPLY`, `STABLECOIN_TREASURY_HOLDINGS`.
- `CRYPTO_LISTED_PROXY` — named listed company with material crypto exposure.
- `CRYPTO_MARKET_CAP`, `BTC_DOMINANCE`.

**Prompt:**

> Build a dated table of **crypto regulation, tax and market-structure events that
> transmit into listed equity markets**, in India and the US, from **1 January
> 2024 to today**. Include India's tax and TDS rules, the status of any bill, and
> RBI/SEBI positions. Include US legislation, SEC enforcement, stablecoin rules
> and spot ETF approvals. Add monthly BTC and ETH ETF net flows, global crypto AUM,
> stablecoin supply and stablecoin Treasury holdings, with sources. Name listed
> companies with material crypto or blockchain exposure where the exposure is
> disclosed in filings. Do not include token price predictions. Output only the
> CSV contract.

---

## Block 8 — `commodities.csv`

Demand change, not just price. What is being consumed, by whom, and what that
means for Indian input costs and exporters.

Key series:

- `BRENT`, `HENRY_HUB`, `IN_LNG_IMPORT`, `OPEC_SPARE_CAPACITY`,
  `US_CRUDE_INVENTORY`, `US_SHALE_RIG_COUNT`.
- `GOLD`, `SILVER`, `COPPER`, `ALUMINIUM`, `LITHIUM_CARBONATE`, `URANIUM`.
- `NDF_RARE_EARTH`, `NEODYMIUM`, `GALLIUM`, `GERMANIUM`.
- `CHINA_COMMODITY_DEMAND_<METAL>`, `INDIA_COMMODITY_DEMAND_<METAL>`.
- `WHEAT`, `RICE`, `SUGAR`, `PALM_OIL`, `RUBBER`.
- `FREIGHT_BALTIC_DRY`, `CONTAINER_RATE`, `RED_SEA_DIVERSION`.

**Prompt:**

> Build a dated table of **commodity demand, supply and price changes that matter
> for Indian equities**, from **1 January 2024 to today**. Cover crude, gas, gold,
> silver, copper, aluminium, lithium, uranium, rare earths and key agri
> commodities. For each row give the level, the direction, and the demand or
> supply driver: China demand, India demand, OPEC policy, sanctions, weather,
> freight disruption or inventory. Add Baltic Dry and container rates and Red Sea
> diversion status. In the note name the Indian sectors that win or lose: oil
> marketers, paint, autos, tyres, cement, power, gold financiers, agri. Use EIA,
> OPEC, LME, CME, World Bank Pink Sheet, FAO and shipping indices. Output only the
> CSV contract.

---

## Block 9 — `climate.csv`

Physical risk and transition policy, with the domains and companies affected.

Key series:

- `IN_HEAT_DAYS_<REGION>`, `IN_MONSOON_DEPARTURE`, `IN_RAINFALL_DEPARTURE`,
  `IN_FLOOD_EVENT_<NAME>`, `IN_CYCLONE_<NAME>`.
- `GLOBAL_TEMP_ANOMALY`, `CO2_PPM`, `SEA_LEVEL_RISE`.
- `EU_CBAM_MILESTONE`, `IN_CARBON_MARKET_PRICE`, `IN_CCTS_COVERAGE`.
- `IN_RENEWABLE_CAPACITY`, `IN_SOLAR_ADDITION`, `IN_WIND_ADDITION`,
  `IN_COAL_SHARE`, `IN_PEAK_DEMAND`.
- `IN_WATER_STRESS_<REGION>`, `IN_CROP_YIELD_IMPACT_<CROP>`.
- `INSURANCE_LOSS_<EVENT>`, `CLIMATE_ADAPTATION_CAPEX`.

**Prompt:**

> Build a dated table of **climate events, transition policy and the Indian
> domains they affect**, from **1 January 2024 to today**. Cover heat, monsoon,
> rainfall, floods and cyclones; global temperature and CO2; EU CBAM milestones;
> India's carbon market and CCTS; renewable and coal capacity, peak demand and
> water stress. For each row state the affected domain — power, agriculture,
> insurance, cement, steel, shipping, real estate, FMCG, pharma — and name listed
> companies only where the filing or official release names them. Include
> adaptation capex and insured losses where published. Use IMD, CEA, MNRE, MoEFCC,
> Copernicus, NOAA, Swiss Re and company filings. Output only the CSV contract.

---

## Optional — synthesis brief (not imported)

Run this after the CSVs, in a tool that can read them back. Keep it to one page.

> Act as a macro strategist for an India-focused equity investor. Using only the
> rows in the attached CSV files and their source URLs, write a one-page brief
> dated today with five sections: (1) the rates and bond-market regime in the US
> and India, and what is priced versus what is not; (2) the flow picture — who is
> buying Indian equities and why; (3) the China concentration risk, ranked by
> sector, with the clearest China+1 beneficiaries; (4) the policy path of the
> named decision-makers and the technology priorities with money behind them;
> (5) the three commodity, crypto and climate variables most likely to change
> sector earnings in the next two quarters. For every claim cite a `source_url`
> from the data. Mark anything that is inference as `inference`, and do not
> invent a number that is not in the CSV.

---

## How to hand the files back

Save each block as a `.csv` in the project folder, then:

```powershell
uv run sm import research "C:\path\rates.csv"
uv run sm import research "C:\path\bonds.csv"
uv run sm import research "C:\path\flows.csv"
uv run sm import research "C:\path\china.csv"
uv run sm import research "C:\path\policymakers.csv"
uv run sm import research "C:\path\tech.csv"
uv run sm import research "C:\path\crypto.csv"
uv run sm import research "C:\path\commodities.csv"
uv run sm import research "C:\path\climate.csv"
```

Then inspect:

```powershell
uv run sm macro-context
uv run sm macro-context --dimension china
uv run sm macro-context --country IN --days 90
uv run sm macro-context --symbol EXAMPLE
uv run sm analyze --symbol EXAMPLE
```

`sm analyze` shows any macro-context events linked to that symbol. These rows are
**context signals**. They are deliberately excluded from allocation weights until
they survive walk-forward validation — same rule as the rest of the research
layer.

## Derived symbol-to-theme map

Any macro row that names a ticker in `symbol` and a `theme` becomes part of an
evidence map. Multi-ticker rows (`EXAMPLE;SAMPLE1`) are expanded to one record per
company.

```powershell
uv run sm exposures
uv run sm exposures --dimension china
uv run sm exposures --theme china
uv run sm exposures --symbol EXAMPLE
uv run sm exposures --symbol EXAMPLE --notes
uv run sm analyze --symbol EXAMPLE
```

`--dimension` filters by the research leg (`china`, `tech`, `commodities`, …).
`--theme` is a substring filter on the granular theme (`china_plus_one`,
`import_dependence`, `semiconductors`, `rare_earths`, …).

The map is deterministic:

- recency weight = `0.5 ** (age_days / 365)`;
- `evidence` = `weight_mass / (weight_mass + 2)`, a 0–1 saturation score;
- `tilt` = signed stance weight / weight mass, from −1 to +1;
- `signal` = `tailwind` if tilt ≥ 0.2, `headwind` if ≤ −0.2, else `mixed`/`neutral`.

This is **evidence strength, not revenue exposure**. A score of 59 means several
recent sourced rows, not 59% of revenue. It is excluded from allocation.

## Live policy and macro headlines

Google News RSS is free and needs no key. Headlines are fetched per topic, stored
under a synthetic ticker (`MACRO:FED`, `MACRO:RBI`, …), and scored by the same
deterministic sentiment engine as company news. `sm daily` refreshes them.

```powershell
uv run sm ingest macro-news --topic all --days 2
uv run sm ingest macro-news --topic rbi --days 7
uv run sm macro-news --days 7
uv run sm macro-news --topic fed
```

Topics: `fed`, `us_policy`, `rbi`, `bonds`, `flows`, `india_policy`, `sebi`,
`china`, `tech_policy`, `crypto`, `commodities`, `climate`.

## Validation

The event study takes every macro row that names a ticker, uses only the stance
known on that date, and measures the forward return. It compares tailwind and
headwind rows and reports a directional hit rate.

```powershell
uv run sm validate-exposure --horizon 21
```

With 13 usable observations the current verdict is `insufficient sample`. That is
the honest result, not a failure: the harness can show the map is broken, and it
cannot prove an edge on this sample.



## Suggested cadence

| Block | Refresh | Why |
|---|---|---|
| `rates` | after every FOMC/MPC, plus monthly CPI | the discount rate for everything |
| `bonds` | weekly | prices the growth and supply story |
| `flows` | monthly | confirms or contradicts price action |
| `china` | monthly, and on every export-control headline | the structural supply shock |
| `policymakers` | weekly | statements move sectors before policy does |
| `tech` | quarterly, and on every budget/award | the capex read-through |
| `crypto` | monthly | regulation and ETF flows, not token prices |
| `commodities` | weekly | direct margin input for Indian sectors |
| `climate` | monthly, and on every extreme event | physical risk and transition capex |
