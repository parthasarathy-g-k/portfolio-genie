# Macro backfill for validation (2022–2025)

Use this pack **once** to give `sm validate-exposure` a usable sample. The live
pack in [`MACRO_RESEARCH_PROMPT.md`](MACRO_RESEARCH_PROMPT.md) covers the present;
this one covers the past and forces every row to name the companies that were
actually affected at the time.

## Why this exists

The current event study has only a handful of usable observations. That is too
few to distinguish signal from noise: adding a few rows for one symbol can move
the result materially. More code cannot fix that. More dated, symbol-tagged
events can.

Target: **300–500 rows**, of which **at least 150** name at least one NSE ticker.

## The five rules that make or break the sample

1. **Point-in-time, no hindsight.** Tag a company only if a reader on the event
   date could have known the link from a filing, order, plant, product or
   official release. Do not tag a 2022 policy with a company that only became
   relevant in 2025.
2. **Announcement date, not effective date.** The validator enters at the next
   trading close, so use the date the market learned the news.
3. **Direct exposure only.** No sector proxies. A budget headline is not enough
   for a specific company; a named order or a disclosed segment is. If the link
   is indirect, write `NA` rather than guess.
4. **One to three tickers per row, semicolon-separated.** Pick the most direct
   listed exposure, not the whole ecosystem. If the direction differs by company,
   split into separate rows.
5. **Directional stance where defensible.** Use `india_tailwind` or
   `india_headwind`. Use `neutral` only when the effect is genuinely two-sided.
   Neutral rows are stored but excluded from the headwind/tailwind comparison.

## Preferred validation universe

Use the current NIFTY 500 constituents from your own warehouse. The validator
needs continuous price history, so run `sm coverage` first and tag only symbols
that appear as priced. Short-history listings cannot be validated before their
first price date; the tool reports those rather than guessing.

## Output contract

Same as the live pack:

```csv
kind,dimension,country,series,event_date,event_type,value,unit,stance,symbol,theme,note,source_url
```

- `kind=macro`
- `dimension` ∈ `rates` · `bonds` · `flows` · `china` · `policymaker` · `tech` · `crypto` · `commodities` · `climate`
- `event_date` = the date the market learned it, `YYYY-MM-DD`
- `symbol` = NSE tickers, `;`-separated, or `NA`
- one row per event or per company group, not one row per article
- every row needs a `source_url`

---

## Prompt 1 — master (use if your tool can handle one long run)

> Build a **point-in-time, symbol-tagged macro event dataset for Indian equities
> from 1 January 2022 to 31 December 2025**. This is for a forward-return event
> study, so the only thing that matters is what a reader knew on the event date.
>
> Output only this CSV:
> `kind,dimension,country,series,event_date,event_type,value,unit,stance,symbol,theme,note,source_url`
>
> For every row: `kind=macro`; `country=IN` unless the event is external, then
> `US`/`CN`/`EU`/`GLOBAL`; `series` is a stable snake_case key; `event_date` is the
> announcement or decision date, not the effective date; `value` numeric or `NA`;
> `unit` from the published unit; `stance` is `india_tailwind`, `india_headwind`
> or `neutral`; `symbol` is one to three **NSE tickers with direct exposure**, or
> `NA`; `theme` is a short label; `note` is one factual line; `source_url` is one
> primary source.
>
> Cover these event families, in this order:
> 1. **Policy, orders and capex** — PLI approvals/disbursements, defence
>    contracts and indigenisation lists, semiconductor and electronics approvals,
>    solar/ALMM, green hydrogen, batteries, railways, power transmission, data
>    centres. Tag the named supplier or beneficiary, not the sector.
> 2. **China and trade** — Chinese export controls (gallium/germanium 2023,
>    graphite 2023, antimony 2024, rare earths 2023–2025), US/India/EU tariffs,
>    China+1 relocations. Tag Indian substitutes only where a filing or order
>    names them.
> 3. **Commodities** — crude, gas, gold, copper, aluminium, lithium, uranium,
>    agri. Tag direct input-cost winners and losers, and state the mechanism in
>    the note (e.g. crude up → upstream producer positive, downstream marketer
>    negative), naming only companies with disclosed exposure.
> 4. **Rates and bonds** — Fed and RBI decisions and genuine surprises versus
>    consensus. Tag rate-sensitive bellwethers only when the move was a surprise;
>    otherwise `NA`.
> 5. **Climate** — heatwaves, floods, monsoon shocks, cyclones, CBAM milestones.
>    Tag power, cooling, agri and insurance exposures only where the link is
>    direct.
> 6. **Future tech** — space, AI, semiconductors, quantum, drones, 6G, robotics,
>    fusion, critical minerals. Tag only companies with a named contract, grant,
>    approval or disclosed segment.
>
> Hard rules: no hindsight; no sector-proxy tagging; no more than three tickers
> per row; do not force a ticker when evidence is absent (`NA` is correct); use
> the announcement date; prefer PIB, ministry sites, exchange filings, RBI, Fed,
> MOFCOM, USITC, EIA, LME and company releases over news. Target 300–500 rows,
> at least 150 with a ticker, spread across 2022, 2023, 2024 and 2025. If the
> output is too long, send one calendar year at a time.

---

## Prompt 2 — by year (most reliable)

Run four times, changing only the year.

> Build the same point-in-time, symbol-tagged macro event CSV for **2022** only
> (then repeat for 2023, 2024, 2025). Same contract, same five rules: announcement
> date, direct exposure only, one to three NSE tickers, directional stance where
> defensible, no hindsight. Cover policy and orders, China/trade, commodities,
> rates, climate and future tech. Target 75–125 rows for the year, at least 40
> with a ticker. Output only the CSV. If a company’s link was not knowable in that
> year, write `NA` and move on.

---

## Prompt 3 — China and commodities only (highest hit rate)

> Build a point-in-time symbol-tagged event CSV for **China concentration,
> export controls, tariffs and commodity shocks, 2022–2025**. For each event name
> the Indian listed company with a direct, disclosed exposure: a substitute
> producer, a named customer, an input-cost winner or loser, or a company that
> disclosed the exposure in a filing. One to three NSE tickers per row. State the
> mechanism in the note. Use announcement dates. Output only the CSV contract
> above. Target 120–200 rows, at least 80 with a ticker.

---

## Worked examples

Good row — direct, dated, source-named:

```csv
macro,china,CN,export_control_gallium_germanium,2023-07-03,policy_action,NA,NA,india_headwind,EXAMPLE1;EXAMPLE2,rare_earths,MOFCOM licences gallium and germanium exports; named supply-chain exposure,https://www.mofcom.gov.cn/...
```

Bad rows — do not produce these:

```csv
macro,rates,US,fed_hike,2022-06-15,decision,75,bps,india_headwind,EXAMPLE1;EXAMPLE2;EXAMPLE3,rates,Rate hike is bad for tech
macro,defence,IN,defence_budget_up,2023-02-01,budget,NA,NA,india_tailwind,EXAMPLE1;EXAMPLE2;EXAMPLE3;EXAMPLE4;EXAMPLE5,defence,Higher budget
```

The first is a sector proxy with no direct mechanism. The second tags five
companies on a budget headline; only a named order or disclosed segment counts.

## Hand back and test

```powershell
uv run sm import research "C:\path\backfill_2022.csv"
uv run sm import research "C:\path\backfill_2023.csv"
uv run sm import research "C:\path\backfill_2024.csv"
uv run sm import research "C:\path\backfill_2025.csv"

uv run sm exposures --dimension china
uv run sm validate-exposure --horizon 21
uv run sm validate-exposure --horizon 63
```

Read the result like a skeptic:

- **`insufficient sample`** — still too few usable events; add another year.
- **spread positive but t < 2** — interesting, not actionable.
- **spread positive and t > 2** — suggestive only; it still needs a second regime.
- **spread negative** — the map is not predictive in this sample. Do not allocate
  on it.

The validator enters at the **next trading close** after the event date. That is
deliberate: it avoids same-day look-ahead for announcements made after the bell.
