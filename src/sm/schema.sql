-- Minimal warehouse. Everything is additive: later phases add columns/tables.
CREATE TABLE IF NOT EXISTS instruments (
  isin          VARCHAR PRIMARY KEY,
  nse_symbol    VARCHAR,
  bse_code      VARCHAR,
  yahoo_symbol  VARCHAR,
  name          VARCHAR,
  asset_class   VARCHAR,   -- equity_in | equity_us | mf | etf | debt | gold
  sector        VARCHAR,
  industry      VARCHAR,
  currency      VARCHAR,
  listing_date  DATE,
  is_active     BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS prices_daily (
  isin          VARCHAR,
  trade_date    DATE,
  open          DOUBLE,
  high          DOUBLE,
  low           DOUBLE,
  close         DOUBLE,
  prev_close    DOUBLE,
  volume        BIGINT,
  turnover_lacs DOUBLE,
  delivery_qty  BIGINT,
  delivery_pct  DOUBLE,
  symbol        VARCHAR,
  source        VARCHAR,
  PRIMARY KEY (isin, trade_date)
);

-- Added later: bhavcopy has no ISIN, so symbol is the bridge to broker files.
ALTER TABLE prices_daily ADD COLUMN IF NOT EXISTS symbol VARCHAR;

CREATE TABLE IF NOT EXISTS mf_nav (
  scheme_code   VARCHAR,
  nav_date      DATE,
  nav           DOUBLE,
  isin_growth   VARCHAR,
  isin_reinvest VARCHAR,
  scheme_name   VARCHAR,
  source        VARCHAR,
  ingested_at   TIMESTAMP DEFAULT current_timestamp,
  PRIMARY KEY (scheme_code, nav_date)
);

ALTER TABLE mf_nav ADD COLUMN IF NOT EXISTS category VARCHAR;

-- One row per brain call, so "free" stays measurable.
CREATE TABLE IF NOT EXISTS llm_usage (
  ts            TIMESTAMP DEFAULT current_timestamp,
  task          VARCHAR,
  model         VARCHAR,
  session_id    VARCHAR,
  cost_usd      DOUBLE,
  input_tokens  BIGINT,
  output_tokens BIGINT,
  latency_s     DOUBLE,
  ok            BOOLEAN,
  note          VARCHAR
);

-- Splits/bonuses adjust lots; dividends become cashflows.
CREATE TABLE IF NOT EXISTS corporate_actions (
  isin        VARCHAR,
  symbol      VARCHAR,
  ex_date     DATE,
  action_type VARCHAR,   -- SPLIT | BONUS | DIVIDEND
  ratio       DOUBLE,    -- quantity multiplier for SPLIT/BONUS (1:1 bonus = 2.0)
  amount      DOUBLE,    -- per-share amount for DIVIDEND
  source      VARCHAR,
  PRIMARY KEY (isin, ex_date, action_type)
);

CREATE TABLE IF NOT EXISTS dividends (
  account         VARCHAR,
  isin            VARCHAR,
  symbol          VARCHAR,
  ex_date         DATE,
  quantity        DOUBLE,
  amount_per_share DOUBLE,
  gross_amount    DOUBLE,
  source          VARCHAR,
  PRIMARY KEY (account, isin, ex_date)
);

-- Raw executions. Source of truth for lots and tax.
CREATE TABLE IF NOT EXISTS transactions (
  txn_id      VARCHAR PRIMARY KEY,
  account     VARCHAR,
  isin        VARCHAR,
  symbol      VARCHAR,
  trade_date  DATE,
  side        VARCHAR,   -- BUY | SELL
  quantity    DOUBLE,
  price       DOUBLE,
  exchange    VARCHAR,
  segment     VARCHAR,
  series      VARCHAR,
  order_id    VARCHAR,
  raw_file    VARCHAR
);

CREATE TABLE IF NOT EXISTS congress_trades (
  trade_id       VARCHAR PRIMARY KEY,
  ticker         VARCHAR,
  member         VARCHAR,
  chamber        VARCHAR,
  side           VARCHAR,
  amount_low     DOUBLE,
  amount_high    DOUBLE,
  transaction_date DATE,
  disclosure_date  DATE,
  asset          VARCHAR,
  source         VARCHAR
);

CREATE TABLE IF NOT EXISTS market_positioning (
  as_of        DATE PRIMARY KEY,
  symbol       VARCHAR,
  expiry       VARCHAR,
  put_oi       DOUBLE,
  call_oi      DOUBLE,
  pcr          DOUBLE,
  fii_long     DOUBLE,
  fii_short    DOUBLE,
  fii_long_short DOUBLE,
  source       VARCHAR
);

CREATE TABLE IF NOT EXISTS smart_money_events (
  event_id    VARCHAR PRIMARY KEY,
  country     VARCHAR,
  symbol      VARCHAR,
  holder      VARCHAR,
  holder_type VARCHAR,   -- promoter | wealthy | institution | politician
  event_type  VARCHAR,   -- bulk_deal | block_deal | shareholding | insider
  amount      DOUBLE,
  currency    VARCHAR,
  event_date  DATE,
  note        VARCHAR,
  source_url  VARCHAR
);

CREATE TABLE IF NOT EXISTS govt_awards (
  award_id    VARCHAR PRIMARY KEY,
  country     VARCHAR,
  symbol      VARCHAR,
  recipient   VARCHAR,
  agency      VARCHAR,
  amount      DOUBLE,
  start_date  DATE,
  description VARCHAR,
  source      VARCHAR
);

CREATE TABLE IF NOT EXISTS policy_events (
  event_id    VARCHAR PRIMARY KEY,
  country     VARCHAR,
  symbol      VARCHAR,
  isin        VARCHAR,
  scheme      VARCHAR,
  event_type  VARCHAR,
  amount      DOUBLE,
  currency    VARCHAR,
  event_date  DATE,
  note        VARCHAR,
  source_url  VARCHAR
);

ALTER TABLE policy_events ADD COLUMN IF NOT EXISTS currency VARCHAR;

CREATE TABLE IF NOT EXISTS themes (
  theme      VARCHAR,
  symbol     VARCHAR,
  exposure   DOUBLE,
  rationale  VARCHAR,
  source     VARCHAR,
  PRIMARY KEY (theme, symbol)
);

CREATE TABLE IF NOT EXISTS startup_deals (
  deal_id    VARCHAR PRIMARY KEY,
  company    VARCHAR,
  country    VARCHAR,
  sector     VARCHAR,
  round      VARCHAR,
  amount     DOUBLE,
  currency   VARCHAR,
  deal_date  DATE,
  investors  VARCHAR,
  source_url VARCHAR
);

ALTER TABLE startup_deals ADD COLUMN IF NOT EXISTS currency VARCHAR;

CREATE TABLE IF NOT EXISTS fund_scores (
  scheme_code      VARCHAR,
  as_of            DATE,
  cagr_1y          DOUBLE,
  cagr_3y          DOUBLE,
  vol              DOUBLE,
  max_dd           DOUBLE,
  sharpe           DOUBLE,
  downside_capture DOUBLE,
  score            DOUBLE,
  PRIMARY KEY (scheme_code, as_of)
);

CREATE TABLE IF NOT EXISTS watchlist (
  symbol    VARCHAR,
  market    VARCHAR,
  note      VARCHAR,
  added_on  DATE,
  PRIMARY KEY (symbol, market)
);

CREATE TABLE IF NOT EXISTS listed_startups (
  symbol    VARCHAR PRIMARY KEY,
  company   VARCHAR,
  sector    VARCHAR,
  listed_on DATE,
  note      VARCHAR,
  source    VARCHAR
);

CREATE TABLE IF NOT EXISTS fund_holdings (
  scheme_code VARCHAR,
  as_of       DATE,
  stock_symbol VARCHAR,
  weight      DOUBLE,
  source      VARCHAR,
  PRIMARY KEY (scheme_code, as_of, stock_symbol)
);

CREATE TABLE IF NOT EXISTS mf_transactions (
  txn_id      VARCHAR PRIMARY KEY,
  account     VARCHAR,
  scheme_code VARCHAR,
  scheme_name VARCHAR,
  trade_date  DATE,
  side        VARCHAR,
  units       DOUBLE,
  nav         DOUBLE,
  amount      DOUBLE,
  source      VARCHAR
);

CREATE TABLE IF NOT EXISTS cash_balances (
  account  VARCHAR PRIMARY KEY,
  amount   DOUBLE,
  currency VARCHAR,
  as_of    DATE
);

CREATE TABLE IF NOT EXISTS us_positions (
  account    VARCHAR,
  symbol     VARCHAR,
  name       VARCHAR,
  quantity   DOUBLE,
  avg_cost   DOUBLE,
  currency   VARCHAR,
  source     VARCHAR,
  as_of      DATE,
  PRIMARY KEY (account, symbol)
);

ALTER TABLE us_positions ADD COLUMN IF NOT EXISTS market_price DOUBLE;
ALTER TABLE us_positions ADD COLUMN IF NOT EXISTS market_value DOUBLE;

CREATE TABLE IF NOT EXISTS us_lots (
  lot_id    VARCHAR PRIMARY KEY,
  account   VARCHAR,
  symbol    VARCHAR,
  buy_date  DATE,
  quantity  DOUBLE,
  remaining DOUBLE,
  price     DOUBLE,
  currency  VARCHAR
);

CREATE TABLE IF NOT EXISTS us_realized (
  sell_txn_id VARCHAR,
  lot_id      VARCHAR,
  account     VARCHAR,
  symbol      VARCHAR,
  sell_date   DATE,
  buy_date    DATE,
  quantity    DOUBLE,
  buy_price   DOUBLE,
  sell_price  DOUBLE,
  pnl         DOUBLE,
  holding_days INTEGER,
  term        VARCHAR,
  PRIMARY KEY (sell_txn_id, lot_id)
);

CREATE TABLE IF NOT EXISTS us_transactions (
  txn_id     VARCHAR PRIMARY KEY,
  account    VARCHAR,
  symbol     VARCHAR,
  trade_date DATE,
  side       VARCHAR,
  quantity   DOUBLE,
  price      DOUBLE,
  amount     DOUBLE,
  commission DOUBLE,
  currency   VARCHAR,
  source     VARCHAR
);

-- Open lots after FIFO matching.
CREATE TABLE IF NOT EXISTS lots (
  lot_id      VARCHAR PRIMARY KEY,
  account     VARCHAR,
  isin        VARCHAR,
  symbol      VARCHAR,
  buy_date    DATE,
  quantity    DOUBLE,
  remaining   DOUBLE,
  price       DOUBLE,
  source      VARCHAR
);

ALTER TABLE lots ADD COLUMN IF NOT EXISTS term VARCHAR;

-- Closed portions, with holding period for tax treatment.
CREATE TABLE IF NOT EXISTS realized (
  sell_txn_id   VARCHAR,
  lot_id        VARCHAR,
  account       VARCHAR,
  isin          VARCHAR,
  symbol        VARCHAR,
  sell_date     DATE,
  buy_date      DATE,
  quantity      DOUBLE,
  buy_price     DOUBLE,
  sell_price    DOUBLE,
  pnl           DOUBLE,
  holding_days  INTEGER,
  term          VARCHAR,  -- LONG | SHORT | UNKNOWN
  PRIMARY KEY (sell_txn_id, lot_id)
);

CREATE TABLE IF NOT EXISTS mf_positions (
  account      VARCHAR,
  scheme_code  VARCHAR,
  scheme_name  VARCHAR,
  units        DOUBLE,
  avg_cost     DOUBLE,
  buy_date     DATE,
  source       VARCHAR,
  PRIMARY KEY (account, scheme_code)
);

CREATE TABLE IF NOT EXISTS fundamentals (
  isin             VARCHAR,
  period_end       DATE,
  fiscal_year      INTEGER,
  fiscal_period    VARCHAR,   -- FY | Q1..Q4
  form             VARCHAR,   -- 10-K | 10-Q | XBRL
  known_at         DATE,
  revenue          DOUBLE,
  gross_profit     DOUBLE,
  operating_income DOUBLE,
  net_income       DOUBLE,
  eps_diluted      DOUBLE,
  total_assets     DOUBLE,
  total_liabilities DOUBLE,
  equity           DOUBLE,
  cash             DOUBLE,
  total_debt       DOUBLE,
  cfo              DOUBLE,
  capex            DOUBLE,
  shares_diluted   DOUBLE,
  source           VARCHAR,
  raw_url          VARCHAR,
  PRIMARY KEY (isin, period_end, fiscal_period)
);

ALTER TABLE fundamentals ADD COLUMN IF NOT EXISTS symbol VARCHAR;
ALTER TABLE fundamentals ADD COLUMN IF NOT EXISTS currency VARCHAR;
ALTER TABLE fundamentals ADD COLUMN IF NOT EXISTS sector VARCHAR;
ALTER TABLE fundamentals ADD COLUMN IF NOT EXISTS industry VARCHAR;

-- Adjusted history for indicators, kept separate from bhavcopy EOD.
CREATE TABLE IF NOT EXISTS prices_history (
  isin       VARCHAR,
  symbol     VARCHAR,
  trade_date DATE,
  open       DOUBLE,
  high       DOUBLE,
  low        DOUBLE,
  close      DOUBLE,
  volume     BIGINT,
  source     VARCHAR,
  PRIMARY KEY (isin, trade_date)
);

CREATE TABLE IF NOT EXISTS technical_scores (
  isin       VARCHAR,
  symbol     VARCHAR,
  as_of      DATE,
  composite  DOUBLE,
  trend      DOUBLE,
  momentum   DOUBLE,
  relative_strength DOUBLE,
  volume     DOUBLE,
  structure  DOUBLE,
  volatility DOUBLE,
  rsi        DOUBLE,
  atr_pct    DOUBLE,
  ret_3m     DOUBLE,
  ret_6m     DOUBLE,
  ret_12m    DOUBLE,
  above_50dma BOOLEAN,
  above_200dma BOOLEAN,
  PRIMARY KEY (isin, as_of)
);

CREATE TABLE IF NOT EXISTS news_items (
  news_id      VARCHAR PRIMARY KEY,
  symbol       VARCHAR,
  published_at TIMESTAMP,
  title        VARCHAR,
  source       VARCHAR,
  url          VARCHAR,
  sentiment    DOUBLE,
  events       VARCHAR,
  ingested_at  TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS sentiment_daily (
  symbol      VARCHAR,
  as_of       DATE,
  score       DOUBLE,
  items       INTEGER,
  label       VARCHAR,
  events      VARCHAR,
  PRIMARY KEY (symbol, as_of)
);

CREATE TABLE IF NOT EXISTS validation_factors (
  run_at       TIMESTAMP DEFAULT current_timestamp,
  model        VARCHAR,
  horizon      INTEGER,
  factor       VARCHAR,
  observations BIGINT,
  mean_ic      DOUBLE,
  ic_positive  DOUBLE,
  t_stat       DOUBLE,
  mean_spread  DOUBLE
);

ALTER TABLE validation_factors ADD COLUMN IF NOT EXISTS model VARCHAR;

CREATE TABLE IF NOT EXISTS validation_runs (
  run_at        TIMESTAMP DEFAULT current_timestamp,
  model         VARCHAR,
  horizon       INTEGER,
  observations  BIGINT,
  dates         INTEGER,
  mean_ic       DOUBLE,
  ic_positive   DOUBLE,
  t_stat        DOUBLE,
  mean_spread   DOUBLE,
  spread_positive DOUBLE,
  verdict       VARCHAR
);

ALTER TABLE validation_runs ADD COLUMN IF NOT EXISTS first_half_ic DOUBLE;
ALTER TABLE validation_runs ADD COLUMN IF NOT EXISTS second_half_ic DOUBLE;

CREATE TABLE IF NOT EXISTS insider_trades (
  trade_id      VARCHAR PRIMARY KEY,
  symbol        VARCHAR,
  company       VARCHAR,
  person        VARCHAR,
  category      VARCHAR,
  trade_date    DATE,
  intimated     DATE,
  mode          VARCHAR,
  side          VARCHAR,   -- BUY | SELL
  quantity      DOUBLE,
  value         DOUBLE,
  security_type VARCHAR,
  remarks       VARCHAR
);

CREATE TABLE IF NOT EXISTS macro_daily (
  series     VARCHAR,   -- US10Y | DXY | BRENT | USDINR
  trade_date DATE,
  value      DOUBLE,
  source     VARCHAR,
  PRIMARY KEY (series, trade_date)
);

CREATE TABLE IF NOT EXISTS flows_daily (
  trade_date DATE,
  category   VARCHAR,   -- FII/FPI | DII
  buy_value  DOUBLE,
  sell_value DOUBLE,
  net_value  DOUBLE,
  source     VARCHAR,
  PRIMARY KEY (trade_date, category)
);

-- Top-down research context. Qualitative and numeric rows imported from
-- docs/MACRO_RESEARCH_PROMPT.md. Context only; never an allocation input.
CREATE TABLE IF NOT EXISTS macro_events (
  event_id    VARCHAR PRIMARY KEY,
  dimension   VARCHAR,   -- rates | bonds | flows | china | policymaker | tech | crypto | commodities | climate
  country     VARCHAR,   -- US | IN | CN | EU | JP | GLOBAL
  series      VARCHAR,   -- stable metric or key, e.g. FED_FUNDS_UPPER, RBI_REPO
  event_date  DATE,
  event_type  VARCHAR,   -- decision | level | change | stance | speech | appointment | deal | risk | forecast
  value       DOUBLE,
  unit        VARCHAR,   -- pct | bps | usd_bn | inr_cr | index | share_pct | count
  stance      VARCHAR,   -- supportive | restrictive | neutral | escalating | easing
  symbol      VARCHAR,
  theme       VARCHAR,
  note        VARCHAR,
  source_url  VARCHAR
);

CREATE TABLE IF NOT EXISTS events (
  event_id    VARCHAR PRIMARY KEY,
  event_date  DATE NOT NULL,
  known_at    DATE,
  scope       VARCHAR,
  market      VARCHAR,
  symbol      VARCHAR,
  sector      VARCHAR,
  category    VARCHAR,
  event_type  VARCHAR,
  title       VARCHAR,
  detail      VARCHAR,
  expectation VARCHAR,
  source      VARCHAR,
  source_url  VARCHAR,
  cluster_key VARCHAR
);

CREATE TABLE IF NOT EXISTS event_reactions (
  event_id         VARCHAR,
  symbol           VARCHAR,
  window_days      INTEGER,
  raw_return       DOUBLE,
  benchmark_return DOUBLE,
  expected_return  DOUBLE,
  car              DOUBLE,
  z                DOUBLE,
  computed_at      TIMESTAMP,
  PRIMARY KEY (event_id, symbol, window_days)
);

CREATE TABLE IF NOT EXISTS event_studies (
  run_at        TIMESTAMP DEFAULT current_timestamp,
  category      VARCHAR,
  event_type    VARCHAR,
  window_days   INTEGER,
  events        INTEGER,
  units         INTEGER,
  mean_car      DOUBLE,
  median_car    DOUBLE,
  hit_rate      DOUBLE,
  t_cross       DOUBLE,
  t_bmp         DOUBLE,
  t_cluster     DOUBLE,
  unconditional DOUBLE,
  verdict       VARCHAR
);

CREATE TABLE IF NOT EXISTS index_constituents (
  index_name VARCHAR,
  symbol     VARCHAR,
  company    VARCHAR,
  industry   VARCHAR,
  isin       VARCHAR,
  as_of      DATE,
  PRIMARY KEY (index_name, symbol)
);

CREATE TABLE IF NOT EXISTS us_regime_daily (
  trade_date   DATE PRIMARY KEY,
  index_close  DOUBLE,
  sma50        DOUBLE,
  sma200       DOUBLE,
  drawdown_52w DOUBLE,
  vix          DOUBLE,
  vix_percentile DOUBLE,
  breadth      DOUBLE,
  score        DOUBLE,
  state        VARCHAR
);

CREATE TABLE IF NOT EXISTS regime_daily (
  trade_date   DATE PRIMARY KEY,
  nifty_close  DOUBLE,
  sma50        DOUBLE,
  sma200       DOUBLE,
  drawdown_52w DOUBLE,
  vix          DOUBLE,
  vix_percentile DOUBLE,
  breadth      DOUBLE,
  score        DOUBLE,
  state        VARCHAR
);

CREATE TABLE IF NOT EXISTS scores (
  isin             VARCHAR,
  symbol           VARCHAR,
  as_of            DATE,
  model            VARCHAR,
  composite        DOUBLE,
  profitability    DOUBLE,
  growth           DOUBLE,
  balance_sheet    DOUBLE,
  cash_quality     DOUBLE,
  valuation        DOUBLE,
  tier             VARCHAR,
  roe              DOUBLE,
  roa              DOUBLE,
  pe               DOUBLE,
  pb               DOUBLE,
  revenue_cagr     DOUBLE,
  stale_valuation  BOOLEAN,
  PRIMARY KEY (isin, as_of, model)
);

ALTER TABLE scores ADD COLUMN IF NOT EXISTS pe_suspect BOOLEAN;

CREATE TABLE IF NOT EXISTS data_health (
  ts        TIMESTAMP DEFAULT current_timestamp,
  dataset   VARCHAR,
  rows      BIGINT,
  max_date  DATE,
  status    VARCHAR,   -- ok | stale | failed
  note      VARCHAR
);
