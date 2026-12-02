# Perplexity Deep Research — prompt pack

We already automate, so **do not research these**:

- US congressional trades — free API wired into the tool.
- US federal contracts and grants — USAspending API wired in.
- Prices, NAVs, financial statements — already ingested.

What we need from research is the **India-specific, disclosure-based context** that has no clean API.

For the top-down layer — Fed/RBI rates, bond markets, FII/FPI and DII flows,
China concentration, decision-makers, future-tech policy, crypto, commodities and
climate — use [`MACRO_RESEARCH_PROMPT.md`](MACRO_RESEARCH_PROMPT.md).

For the **historical, symbol-tagged backfill (2022–2025)** that makes
`sm validate-exposure` testable, use
[`MACRO_BACKFILL_PROMPT.md`](MACRO_BACKFILL_PROMPT.md).

---

## Rules for the output

1. **CSV only.** No markdown tables, no prose inside the data.
2. **One row per event.** Do not aggregate multiple orders into one row.
3. **Every row needs a source URL.** PIB, ministry site, exchange filing, Parliament answer, company release.
4. **Never estimate.** If a number is not disclosed, write `NA`.
5. Dates as `YYYY-MM-DD`. Amounts numeric only, no commas or symbols.
6. `symbol` must be the exact NSE ticker (e.g. `EXAMPLE1`, `EXAMPLE2`, `EXAMPLE3`).
7. Use `currency` = `INR` (amounts in **₹ crore**) or `USD` (amounts in **$ million**).
8. Deduplicate. If two sources report the same order, keep one row and cite the stronger source.
9. If the response is too long, split it: send Block 1 first, then 2, 3, 4 separately.

---

## Block 1 — `policy_events.csv`

Government incentives, approvals, orders and disbursements for listed Indian companies.

```csv
kind,country,symbol,isin,scheme,event_type,amount,currency,event_date,note,source_url
```

Definitions:

- `kind` = `policy`
- `country` = `IN`
- `scheme` = exact name, e.g. `PLI Large Scale Electronics`, `Semicon 2.0`, `India Semiconductor Mission`, `PLI ACC Battery`, `PM Surya Ghar`, `FAME/PM E-DRIVE`, `Defence Positive Indigenisation List VI`, `PLI Auto`, `PLI Pharma`, `PLI Textiles`, `PLI Drones`, `PLI White Goods`, `National Green Hydrogen Mission`, `Railways capex order`
- `event_type` = `approval` | `disbursement` | `order` | `incentive` | `subsidy` | `contract`
- `amount` = ₹ crore

Cover, where evidence exists:

- PLI across 14 sectors (electronics, IT hardware, pharma, medical devices, autos, textiles, drones, white goods, solar, ACC battery, specialty steel, food, telecom, bulk drugs)
- Semicon India / ISM / DLI approvals
- Defence indigenisation lists and confirmed orders
- Solar / ALMM / module capacity
- Green hydrogen / electrolyser
- Railways, water, power transmission, data centres
- State-level incentives where a listed company is named

**Prompt:**

> Compile a verified event-level dataset of Indian government incentives, approvals, orders and disbursements for **NSE-listed companies**, from **1 January 2024 to today**. Use PIB releases, ministry sites, Parliament answers (sansad.in), exchange filings and company releases. Output only the CSV above. One row per event. Amounts in ₹ crore. If an amount, date or ticker is not disclosed, write `NA` and still include the row if the event is confirmed. Prefer primary government sources over news. Do not include unlisted companies or private subsidiaries unless the parent is listed, and then name the listed parent. Target 150–400 rows, prioritising defence, semiconductors, electronics, solar, green hydrogen, batteries, railways and telecom.

---

## Block 2 — `themes.csv`

Which listed companies are genuinely exposed to future themes.

```csv
kind,country,symbol,isin,scheme,event_type,amount,currency,event_date,note,source_url,theme,exposure,rationale,source
```

Definitions:

- `kind` = `theme`
- `theme` = short label: `Semiconductors`, `Defence indigenisation`, `Green hydrogen`, `Solar manufacturing`, `Battery & EV`, `Data centres`, `AI infrastructure`, `Space`, `Water`, `Railways`, `Power transmission`, `Electronic components`, `Precision manufacturing`, `Financial inclusion`
- `exposure` = `0.0` to `1.0`. Use revenue/order contribution or stated strategic focus. Do not guess.
- `rationale` = one or two lines with the evidence.
- `source` = filing, order, annual report or credible analyst note URL.

**Prompt:**

> For the **Nifty 500**, map companies to future-facing themes only where there is evidence in filings, orders, capex announcements or segment disclosures. Output the CSV above with `kind=theme`. Exposure must be a number between 0 and 1 reflecting revenue or order-book contribution, not sentiment. One row per company-theme pair. Omit a company-theme pair if evidence is weak. Include a rationale and a source URL for every row. Do not assign more than four themes to any company.

---

## Block 3 — `smart_money.csv`

Disclosed Indian promoter / wealthy-investor activity.

> **Important:** India has **no STOCK Act equivalent**. MPs disclose assets in election affidavits, not securities trades. Do not present politician trades as if they were disclosed. Only include what is publicly filed.

```csv
kind,country,symbol,holder,holder_type,event_type,amount,currency,event_date,note,source_url
```

Definitions:

- `kind` = `smart_money`
- `holder_type` = `promoter` | `wealthy` | `institution`
- `event_type` = `bulk_buy` | `bulk_sell` | `block_buy` | `block_sell` | `shareholding_up` | `shareholding_down` | `insider_buy` | `insider_sell`
- `amount` = ₹ crore (transaction value or change in holding value)

**Prompt:**

> Compile publicly disclosed smart-money activity in **NSE-listed Indian companies** from **1 January 2025 to today**: bulk deals, block deals, promoter-group shareholding changes, and holdings of well-known investors that are disclosed in exchange filings or shareholding patterns. Output the CSV above. Do not include rumoured or inferred trades, and do not describe politicians' trades — India has no trade-disclosure regime. Every row needs the exchange filing or official disclosure URL. Amounts in ₹ crore.

---

## Block 4 — `startup_deals.csv`

Private-market read-through for future themes.

```csv
kind,country,company,sector,round,amount,currency,deal_date,investors,source_url
```

Definitions:

- `kind` = `startup`
- `country` = `IN` or `US`
- `sector` = `AI`, `Semiconductors`, `Defence`, `Space`, `Climate`, `Fintech`, `Health`, `Robotics`, `Data infrastructure`, `EV`
- `round` = `Seed`, `Series A`, `Series B`, `Series C+`, `Growth`, `Debt`
- `amount` in `currency` (`USD` = $ million, `INR` = ₹ crore)

**Prompt:**

> Compile startup funding rounds from **1 January 2025 to today** in India and the US, focused on AI, semiconductors, defence, space, climate, robotics, data infrastructure and EVs. Output the CSV above. Use Entrackr, Inc42, TechCrunch, company announcements or regulatory filings. One row per round. Amounts in $ million for US and ₹ crore for India. Include lead investors. Do not include rumoured rounds. Target 100–250 rows, prioritising rounds above $10M / ₹80 crore.

---

## Block 5 — `fund_holdings.csv` (for overlap)

```csv
scheme_code,scheme_name,stock_symbol,weight,as_of
```

One row per fund-stock pair, from AMFI monthly portfolio disclosures or the AMC factsheet.

**Prompt:**

> For the mutual fund schemes you choose to analyse, extract the latest disclosed
> equity portfolio holdings: scheme name, stock name/ticker, weight as a
> percentage of NAV, and the disclosure date. Output the CSV above. Use AMFI
> monthly portfolio disclosures or the AMC factsheet. One row per stock per
> scheme. Do not invent weights; if a scheme is a debt/liquid fund, mark it and
> skip equity holdings. Replace the placeholder list below with your own scheme
> names: `Example Flexi Cap Fund`, `Example Index Fund`, `Example Hybrid Fund`.

Import with:

```powershell
uv run sm import fund-holdings "C:\path\fund_holdings.csv"
uv run sm overlap
```

## Block 6 - `listed_startups.csv` (extend the curated list)

```csv
symbol,company,sector,note
```

The seed list covers the well-known 2021-2025 listings. Add any name you want
tracked as a new-age company. Membership is editorial, so the prompt should
not invent tickers.

**Prompt:**

> I have a list of Indian companies listed on NSE that are "new-age" or
> startup-origin. For each company below, give me the NSE ticker symbol, the
> legal company name, a short sector label, and one line on what the business
> does. If a company is not listed, say "not listed" instead of guessing a
> ticker. Output CSV only: symbol,company,sector,note
>
> Companies: [paste your list]

Then:

```powershell
uv run sm import startup-list "C:\path\listed_startups.csv"
uv run sm screen --sleeve startup
```

## Block 7 - What cannot be bought as data: Indian politician holdings

There is no Indian equivalent of the US STOCK Act. MPs and ministers disclose
assets in election affidavits, not securities transactions, and there is no
periodic trade feed. **Do not** ask a research tool for "stocks owned by Indian
politicians" — any answer will be inference dressed as fact.

What is legitimately usable, and already in the tool:

- `sm screen --sleeve policy` — companies with disclosed PLI approvals,
  government orders and theme exposure. This is policy exposure, not ownership.
- `sm smart-money --symbol X` — promoter/insider PIT disclosures and
  bulk/block deals.
- `sm screen --sleeve congress` — US congressional trades, where disclosure
  does exist.

## Block 8 - `events.csv` (geopolitics, budgets, elections)

```csv
event_date,category,event_type,title,symbol,market,detail,source_url
```

No reliable free machine feed exists for these (GDELT is blocked from this
network). A research pass supplies a small, factual list instead.

**Prompt:**

> List dated, market-relevant events for India and the US from 2024 onwards:
> union budgets, general elections and results, major geopolitical conflicts
> involving India, large RBI/Fed policy regime changes, and national elections
> in the US. For each give: exact date, a one-line factual title, and a source
> URL. Do not include routine monthly data releases. Do not infer market
> reactions. Output CSV only with the header:
> event_date,category,event_type,title,symbol,market,detail,source_url
> Leave `symbol` blank for market-wide events.

Then:

```powershell
uv run sm import events "C:\path\events.csv"
uv run sm event-study --category geopolitics --window 1
```

## How to hand the files back

Save each block as a `.csv` and put them anywhere in the project folder, then:

```powershell
uv run sm import research "C:\path\policy_events.csv"
uv run sm import research "C:\path\themes.csv"
uv run sm import research "C:\path\smart_money.csv"
uv run sm import research "C:\path\startup_deals.csv"
```

Then:

```powershell
uv run sm policy --symbol SYMBOL
uv run sm themes --symbol SYMBOL
uv run sm smart-money --symbol SYMBOL
uv run sm startups --sector defence
uv run sm analyze --symbol SYMBOL
```

The tool will show these as context signals. They are **not** in the allocation weights, because none of them has been validated as a return predictor.
