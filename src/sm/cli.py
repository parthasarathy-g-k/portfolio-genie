from __future__ import annotations

import datetime as dt
import sys
import time
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .backtest import exposure_validation, fundamental_validation, validation
from .brain import narrator
from .config import settings
from .connectors import amfi, brain, edgar, indices, mf_history, nse, nse_fundamentals, yahoo
from .connectors import bulk_block as bulk_block_connector
from .connectors import congress as congress_connector
from .connectors import flows as flows_connector
from .connectors import insider as insider_connector
from .connectors import macro as macro_connector
from .connectors import news as news_connector
from .connectors import nse_events as nse_events_connector
from .connectors import positioning as positioning_connector
from .connectors import universe as universe_connector
from .connectors import usaspending as usaspending_connector
from .db import init_db, query
from .features import alternatives, fund_score
from .features import delivery as delivery_engine
from .features import exposure as exposure_engine
from .features import flows as flows_engine
from .features import fundamental as fundamental_engine
from .features import insider as insider_engine
from .features import macro as macro_engine
from .features import regime as regime_engine
from .features import sentiment as sentiment_engine
from .features import us_regime as us_regime_engine
from .importers import (
    corporate_actions,
    fund_holdings,
    indmoney,
    mf,
    mf_tradebook,
    research,
    startup_list,
    zerodha,
    zerodha_xlsx,
)
from .importers import events as events_importer
from .portfolio import allocation as allocation_engine
from .portfolio import cash as cash_engine
from .portfolio import cross_sleeve, fund_allocation, us_allocation, us_tax
from .portfolio import overlap as overlap_engine
from .portfolio import report as portfolio_report
from .portfolio.xirr import cashflows_from_db
from .portfolio.xirr import xirr as compute_xirr
from .research import brief as brief_engine
from .research import events as events_engine
from .research import highrisk as highrisk_engine
from .research import screen as screen_engine
from .scoring import fundamental as fundamental_scoring
from .scoring import technical as technical_scoring

# Windows consoles default to cp1252 and crash on ₹, −, °C or curly quotes in
# live headlines. UTF-8 with replacement keeps the CLI running.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

app = typer.Typer(add_completion=False, no_args_is_help=True)
ingest_app = typer.Typer(no_args_is_help=True, help="Free-source data ingestion.")
import_app = typer.Typer(no_args_is_help=True, help="Broker statement import.")
watch_app = typer.Typer(no_args_is_help=True, help="Watchlist.")
app.add_typer(ingest_app, name="ingest")
app.add_typer(import_app, name="import")
app.add_typer(watch_app, name="watch")
console = Console()


@app.command()
def init() -> None:
    """Create the local warehouse."""
    con = init_db()
    con.close()
    console.print(f"[green]warehouse ready[/] -> {settings.db_path}")


@app.command()
def status() -> None:
    """Row counts and freshness."""
    table = Table(title="warehouse")
    table.add_column("table")
    table.add_column("rows", justify="right")
    table.add_column("max date")
    for name, date_col in (
        ("prices_daily", "trade_date"),
        ("prices_history", "trade_date"),
        ("mf_nav", "nav_date"),
        ("transactions", "trade_date"),
        ("lots", "buy_date"),
        ("dividends", "ex_date"),
        ("mf_positions", "buy_date"),
        ("mf_transactions", "trade_date"),
        ("cash_balances", "as_of"),
        ("us_positions", "as_of"),
        ("us_transactions", "trade_date"),
        ("fundamentals", "period_end"),
        ("scores", "as_of"),
        ("technical_scores", "as_of"),
        ("regime_daily", "trade_date"),
        ("us_regime_daily", "trade_date"),
        ("flows_daily", "trade_date"),
        ("macro_daily", "trade_date"),
        ("macro_events", "event_date"),
        ("insider_trades", "trade_date"),
        ("congress_trades", "transaction_date"),
        ("govt_awards", "start_date"),
        ("policy_events", "event_date"),
        ("themes", "theme"),
        ("startup_deals", "deal_date"),
        ("news_items", "published_at"),
        ("sentiment_daily", "as_of"),
        ("validation_runs", "run_at"),
        ("llm_usage", "ts"),
    ):
        try:
            row = query(f"SELECT count(*) AS n, max({date_col}) AS d FROM {name}").row(0)
            table.add_row(name, f"{row[0]:,}", str(row[1]))
        except Exception as exc:  # noqa: BLE001
            table.add_row(name, "-", f"[red]{exc}[/]")
    console.print(table)


@app.command()
def doctor(network: bool = typer.Option(False, help="Also check free data endpoints.")) -> None:
    """Check local toolchain, warehouse, and brain."""
    console.print(f"data dir      : {settings.data_dir.resolve()}")
    console.print(f"warehouse     : {settings.db_path} (exists={settings.db_path.exists()})")
    try:
        cli = brain.find_cli()
        console.print(f"brain cli     : [green]{cli}[/]")
        console.print(f"brain model   : {settings.brain_model}")
    except FileNotFoundError as exc:
        console.print(f"brain cli     : [red]{exc}[/]")

    if network:
        import httpx

        for label, url in (
            ("AMFI", "https://www.amfiindia.com/spages/NAVAll.txt"),
            ("NSE bhavcopy", nse.url_for(dt.date.today() - dt.timedelta(days=1))),
            (
                "SEC EDGAR",
                "https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/Revenues.json",
            ),
        ):
            try:
                response = httpx.get(
                    url,
                    timeout=30,
                    follow_redirects=True,
                    headers={"User-Agent": "sm/0.1 personal-research"},
                )
                console.print(
                    f"{label:<13}: [green]{response.status_code}[/] {len(response.content):,} bytes"
                )
            except Exception as exc:  # noqa: BLE001
                console.print(f"{label:<13}: [red]{exc}[/]")


@ingest_app.command("mf-nav")
def ingest_mf_nav() -> None:
    """Download and load today's AMFI NAVAll.txt."""
    with console.status("AMFI NAVAll..."):
        result = amfi.ingest()
    console.print(f"[green]mf_nav[/] rows={result['rows']:,} date={result['max_date']}")


@ingest_app.command("bhavcopy")
def ingest_bhavcopy(
    date: str | None = typer.Option(None, "--date", "-d", help="YYYY-MM-DD; default today"),
) -> None:
    """Download one NSE end-of-day bhavcopy."""
    day = dt.date.fromisoformat(date) if date else dt.date.today()
    with console.status(f"NSE bhavcopy {day}..."):
        result = nse.ingest(day)
    console.print(f"[green]prices_daily[/] rows={result['rows']:,} date={result['date']}")


@import_app.command("zerodha-tradebook")
def import_zerodha_tradebook(
    path: str = typer.Argument(..., help="Console -> Reports -> Tradebook CSV"),
    account: str = typer.Option("zerodha"),
    holdings: str | None = typer.Option(
        None, help="Holdings XLSX, to add opening lots missing from the tradebook"
    ),
) -> None:
    """Load executions and FIFO-match lots. Re-importing is idempotent."""
    result = zerodha.import_tradebook(path, account)
    console.print(
        f"[green]tradebook[/] rows={result['rows']} skipped={result['skipped']} "
        f"open_lots={result['open_lots']} closed={result['closed_matches']} "
        f"unallocated={result['unallocated_qty']}"
    )
    if result["unallocated_qty"]:
        console.print(
            "[yellow]warning[/] sells exceeded tracked buys — likely a split/bonus. "
            "Add corporate actions before trusting quantities."
        )
    if holdings:
        reconciled = zerodha_xlsx.reconcile(holdings, account)
        for item in reconciled["added"]:
            console.print(f"  [green]opening[/] {item['symbol']} {item['quantity']:.0f} units")


@import_app.command("zerodha-holdings")
def import_zerodha_holdings(
    path: str = typer.Argument(..., help="Console -> Portfolio -> Holdings CSV"),
    account: str = typer.Option("zerodha"),
) -> None:
    """Fallback snapshot. No buy dates, so tax term is UNKNOWN."""
    result = zerodha.import_holdings(path, account)
    console.print(
        f"[green]holdings[/] lots={result['lots']} skipped={result['skipped']} "
        "(buy dates unavailable; holding period unknown)"
    )


@import_app.command("corporate-actions")
def import_corporate_actions(
    path: str = typer.Argument(..., help="CSV: symbol,ex_date,type,ratio,amount"),
    account: str = typer.Option("zerodha"),
) -> None:
    """Load splits/bonuses/dividends, then re-match existing lots."""
    result = corporate_actions.import_actions(path)
    con = init_db()
    try:
        stats = zerodha.rebuild_lots(con, account)
    finally:
        con.close()
    console.print(
        f"[green]corporate_actions[/] rows={result['rows']} skipped={result['skipped']} "
        f"| replayed: open_lots={stats['open_lots']} dividends={stats['dividends']} "
        f"unallocated={stats['unallocated_qty']}"
    )


@import_app.command("zerodha-xlsx")
def import_zerodha_xlsx(
    path: str = typer.Argument(..., help="Zerodha Console holdings XLSX"),
    account: str = typer.Option("zerodha"),
) -> None:
    """Equity + mutual fund holdings from one Zerodha XLSX."""
    try:
        result = zerodha_xlsx.import_file(path, account)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    equity, funds = result["equity"], result["funds"]
    console.print(
        f"[green]equity[/] symbols={equity['symbols']} lots={equity['lots']} "
        f"| [green]funds[/] matched={funds['funds']} "
        f"unmatched={len(funds['unmatched'])}"
    )
    for miss in funds["unmatched"]:
        console.print(f"  [yellow]?[/] {miss['name']} ({miss['isin']})")


@import_app.command("mf-tradebook")
def import_mf_tradebook(
    path: str = typer.Argument(..., help="Zerodha MF tradebook CSV"),
    account: str = typer.Option("zerodha-mf"),
) -> None:
    """Mutual fund transactions for XIRR."""
    try:
        result = mf_tradebook.import_file(path, account)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]mf_transactions[/] rows={result['rows']} unmatched={len(result['unmatched'])}"
    )
    for isin in result["unmatched"][:5]:
        console.print(f"  [yellow]?[/] {isin}")


@app.command("mf-xirr")
def mf_xirr(account: str | None = typer.Option(None)) -> None:
    """Money-weighted return of the fund sleeve."""
    try:
        result = mf_tradebook.xirr(account)
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/]")
        return
    if result["xirr"] is None:
        console.print("[yellow]no real root[/]")
        return
    console.print(
        f"MF XIRR [bold]{result['xirr'] * 100:.2f}%[/] · "
        f"invested ₹{result['invested']:,.0f} · current ₹{result['current']:,.0f}"
    )


@app.command()
def cash(
    amount: float = typer.Option(..., "--amount"),
    account: str = typer.Option("main"),
) -> None:
    """Set the cash balance used in net worth."""
    cash_engine.set_cash(amount, account)
    console.print(f"[green]cash[/] ₹{amount:,.0f}")


@import_app.command("indmoney")
def import_indmoney(
    path: str = typer.Argument(..., help="INDmoney US holdings or trades XLSX"),
    account: str = typer.Option("indmoney"),
) -> None:
    """US holdings and/or trades from an INDmoney report."""
    try:
        result = indmoney.import_file(path, account)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]us_positions[/] {result['positions']} · "
        f"[green]us_transactions[/] {result['trades']}"
    )
    if result["trades"]:
        stats = us_tax.rebuild(account)
        console.print(
            f"  [green]US lots[/] open={stats['open_lots']} "
            f"closed={stats['closed_matches']} unallocated={stats['unallocated_qty']}"
        )


@app.command("us")
def us_report(account: str | None = typer.Option(None)) -> None:
    """US holdings with USD and INR values."""
    usdinr = None
    try:
        macro = macro_engine.analyse()
        usdinr = macro["series"].get("USDINR", {}).get("value")
    except ValueError:
        pass
    rows = indmoney.summary(account, usdinr)
    if not rows:
        console.print("[yellow]no US positions[/] — run `sm import indmoney FILE`")
        return

    table = Table(title="US holdings", box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("qty", "right"),
        ("avg$", "right"),
        ("ltp$", "right"),
        ("value$", "right"),
        ("P&L$", "right"),
        ("P&L%", "right"),
        ("value₹", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for row in sorted(rows, key=lambda item: item["value"], reverse=True):
        colour = "green" if (row["pnl"] or 0) >= 0 else "red"
        table.add_row(
            row["symbol"],
            f"{row['quantity']:,.3f}",
            f"{row['avg_cost']:,.2f}",
            f"{row['market_price']:,.2f}" if row["market_price"] is not None else "-",
            f"{row['value']:,.2f}",
            f"[{colour}]{row['pnl']:,.2f}[/]",
            f"[{colour}]{row['pnl_pct']:+.1f}%[/]" if row["pnl_pct"] is not None else "-",
            f"{row['value_inr']:,.0f}" if row["value_inr"] is not None else "-",
        )
    console.print(table)

    total_usd = sum(row["value"] for row in rows)
    total_inr = sum(row["value_inr"] or 0 for row in rows)
    console.print(
        f"[dim]{len(rows)} positions · ${total_usd:,.2f} · ₹{total_inr:,.0f}"
        + (f" at {usdinr:.2f}" if usdinr else "")
        + "[/]"
    )


@ingest_app.command("us-prices")
def ingest_us_prices(period: str = typer.Option("2y")) -> None:
    """Price history for every imported US position."""
    frame = query("SELECT DISTINCT symbol FROM us_positions")
    symbols = [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []
    if not symbols:
        console.print("[yellow]no US positions[/] — import holdings first")
        raise typer.Exit(code=1)
    with console.status(f"US prices for {len(symbols)} symbols..."):
        try:
            result = yahoo.ingest_many(symbols, period=period, market="US")
        except ValueError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(code=1) from exc
    console.print(
        f"[green]prices_history[/] loaded {result['loaded']}/{result['requested']} "
        f"rows={result['rows']:,}"
    )


@app.command("us-xirr")
def us_xirr(account: str | None = typer.Option(None)) -> None:
    """Money-weighted return of the US sleeve, in USD."""
    try:
        result = us_tax.xirr(account)
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/]")
        return
    if result["xirr"] is None:
        console.print("[yellow]no real root[/]")
        return
    console.print(
        f"US XIRR [bold]{result['xirr'] * 100:.2f}%[/] · "
        f"invested ${result['invested']:,.2f} · current ${result['current']:,.2f}"
    )


@app.command("us-lots")
def us_lots(account: str | None = typer.Option(None)) -> None:
    """Open US lots with tax term."""
    rows = us_tax.lots(account)
    if not rows:
        console.print("[yellow]no US lots[/] — import a trades report first")
        return
    table = Table(title="US lots", box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("buy date", "left"),
        ("qty", "right"),
        ("price$", "right"),
        ("term", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    today = dt.date.today()
    for row in rows:
        days = (today - row["buy_date"]).days if row["buy_date"] else 0
        term = "LONG" if days >= us_tax.LONG_TERM_DAYS else "SHORT"
        table.add_row(
            row["symbol"],
            str(row["buy_date"] or "-"),
            f"{row['remaining']:,.4f}",
            f"{row['price']:,.2f}",
            term,
        )
    console.print(table)
    console.print(
        f"[dim]US long-term threshold is {us_tax.LONG_TERM_DAYS} days. "
        f"Tax estimate uses {us_tax.LTCG_RATE * 100:.1f}% / {us_tax.STCG_RATE * 100:.1f}% "
        "(STCG slab assumed).[/]"
    )


@app.command("us-risk")
def us_risk(
    single_cap: float = typer.Option(0.15),
    max_positions: int = typer.Option(20),
) -> None:
    """Risk-based allocation across your US holdings."""
    try:
        result = us_allocation.build(single_cap, max_positions)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    table = Table(title="US sleeve · erc", box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("vol", "right"),
        ("tgt", "right"),
        ("value$", "right"),
        ("Δ", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for row in result["positions"][:max_positions]:
        colour = "green" if row["delta"] >= 0 else "red"
        table.add_row(
            row["symbol"],
            f"{row['vol'] * 100:.0f}" if row["vol"] is not None else "-",
            f"{row['target'] * 100:.0f}",
            f"{row['value']:,.1f}",
            f"[{colour}]{row['delta'] * 100:+.1f}[/]",
        )
    console.print(table)

    metrics = result["metrics"]
    console.print(
        f"US ${result['total']:.2f} · vol {metrics['vol'] * 100:.1f}% · "
        f"max drawdown {metrics['max_drawdown'] * 100:.1f}% · "
        f"effective N {metrics['effective_n']:.1f} · "
        f"top-5 {metrics['top5'] * 100:.0f}%"
    )

    for row in result["positions"]:
        if abs(row["delta"]) < 0.02:
            continue
        action = "BUY " if row["delta"] > 0 else "SELL"
        colour = "green" if row["delta"] > 0 else "red"
        amount = abs(row["delta"]) * result["total"]
        console.print(f"[{colour}]{action}[/] {row['symbol']} ${amount:,.2f}")

    if result["excluded"]:
        console.print(
            "[yellow]excluded (insufficient price history)[/] " + ", ".join(result["excluded"])
        )
    console.print("[dim]US risk allocation only. No return forecast.[/]")


@import_app.command("mf-holdings")
def import_mf_holdings(
    path: str = typer.Argument(..., help="CSV: scheme/fund, units, avg_cost"),
    account: str = typer.Option("mf"),
    cutoff: float = typer.Option(0.55, help="Token-overlap threshold (0-1)"),
) -> None:
    """Match fund names to AMFI scheme codes and store units."""
    result = mf.import_holdings(path, account, cutoff)
    console.print(
        f"[green]mf_positions[/] matched={result['matched']} "
        f"unmatched={result['unmatched_count']} "
        f"low_confidence={len(result['low_confidence'])}"
    )
    for miss in result["unmatched"]:
        console.print(f"  [yellow]?[/] {miss['row']} ({miss['reason']})")
        for option in miss.get("suggestions", [])[:2]:
            console.print(f"      {option['code']}  {option['name']}  ({option['score']})")
    for weak in result["low_confidence"]:
        console.print(f"  [yellow]~[/] {weak['row']} -> {weak['matched']} ({weak['score']})")


@app.command("mf")
def mf_report(account: str | None = typer.Option(None)) -> None:
    """Mutual fund valuation at the latest AMFI NAV."""
    rows = mf.valuation(account)
    if not rows:
        console.print("[yellow]no funds[/] — import a holdings CSV first")
        return
    table = Table(title="mutual funds", pad_edge=False, box=None)
    for column, justify in (
        ("fund", "left"),
        ("units", "right"),
        ("avg", "right"),
        ("nav", "right"),
        ("value", "right"),
        ("P&L%", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    for row in rows:
        colour = "green" if (row["pnl"] or 0) >= 0 else "red"
        table.add_row(
            (row["scheme_name"] or "")[:30],
            f"{row['units']:,.3f}",
            f"{row['avg_cost']:,.1f}",
            f"{row['nav']:,.1f}" if row["nav"] is not None else "-",
            f"{row['value']:,.0f}",
            f"[{colour}]{row['pnl_pct']:+.0f}%[/]" if row["pnl_pct"] is not None else "-",
        )
    console.print(table)
    invested = sum(row["invested"] for row in rows)
    value = sum(row["value"] for row in rows)
    pnl = value - invested
    console.print(
        f"[dim]fund sleeve: invested ₹{invested:,.0f} · value ₹{value:,.0f} · "
        f"P&L ₹{pnl:,.0f} ({(pnl / invested * 100) if invested else 0:+.1f}%)[/]"
    )


@ingest_app.command("edgar")
def ingest_edgar(
    cik: str | None = typer.Option(None, help="SEC CIK, a 6-10 digit company identifier"),
    symbol: str | None = typer.Option(None, help="Ticker, e.g. US_SYMBOL (resolves CIK)"),
    years: int = typer.Option(8),
) -> None:
    """US fundamentals from SEC EDGAR companyfacts."""
    if not cik and not symbol:
        raise typer.BadParameter("pass --cik or --symbol")
    try:
        result = edgar.ingest(cik, years, symbol)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]fundamentals[/] isin={result['isin']} "
        f"symbol={result['symbol'] or '-'} rows={result['rows']}"
    )


@ingest_app.command("us-fundamentals")
def ingest_us_fundamentals(years: int = typer.Option(5)) -> None:
    """EDGAR fundamentals for every imported US position."""
    frame = query("SELECT DISTINCT symbol FROM us_positions")
    symbols = [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []
    if not symbols:
        console.print("[yellow]no US positions[/]")
        raise typer.Exit(code=1)

    loaded, skipped = 0, []
    for symbol in symbols:
        try:
            edgar.ingest(None, years, symbol)
            loaded += 1
        except Exception:  # noqa: BLE001 - ETFs often have no company facts
            skipped.append(symbol)
    console.print(f"[green]fundamentals[/] loaded {loaded}/{len(symbols)}")
    if skipped:
        console.print(f"[dim]skipped (no company facts): {', '.join(skipped)}[/]")


@ingest_app.command("us-universe")
def ingest_us_universe(
    period: str = typer.Option("5y"),
    limit: int = typer.Option(0, help="Max tickers this run (0 = all)"),
    skip_prices: bool = typer.Option(False),
    skip_fundamentals: bool = typer.Option(False),
) -> None:
    """S&P 500 universe: constituents, prices, and EDGAR fundamentals."""
    rows = universe_connector.sp500()
    today = dt.date.today()
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO index_constituents
                (index_name, symbol, company, industry, isin, as_of)
            VALUES (?,?,?,?,?,?)
            """,
            [
                ["S&P 500", row["symbol"], row["company"], row["industry"], None, today]
                for row in rows
            ],
        )
    finally:
        con.close()
    console.print(f"[green]constituents[/] S&P 500: {len(rows)}")

    symbols = [row["symbol"] for row in rows]
    if limit:
        symbols = symbols[:limit]

    if not skip_prices:
        with console.status(f"batch prices for {len(symbols)} tickers..."):
            batch = yahoo.ingest_many(symbols, period=period, market="US", chunk_size=20)
        console.print(
            f"[green]prices[/] loaded={batch['loaded']}/{batch['requested']} rows={batch['rows']}"
        )

    if not skip_fundamentals:
        done_frame = query("SELECT DISTINCT upper(symbol) AS symbol FROM fundamentals")
        done = (
            {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
        )
        todo = [symbol for symbol in symbols if symbol not in done]
        loaded, failed = 0, []
        for position, symbol in enumerate(todo, start=1):
            try:
                edgar.ingest(None, 5, symbol)
                loaded += 1
                console.print(f"  [{position}/{len(todo)}] {symbol} ok", highlight=False)
            except Exception as exc:  # noqa: BLE001 - some tickers lack company facts
                failed.append(symbol)
                console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")
        console.print(f"[green]fundamentals[/] loaded {loaded}/{len(todo)} failed {len(failed)}")


@ingest_app.command("prices")
def ingest_prices(
    symbol: str = typer.Option(..., "--symbol", help="e.g. SYMBOL or US_SYMBOL"),
    period: str = typer.Option("2y", help="yfinance period, e.g. 1y, 2y, 5y"),
    market: str = typer.Option("IN", help="IN or US"),
    benchmark: bool = typer.Option(False, help="Also refresh the market benchmark"),
) -> None:
    """Adjusted price history for indicators (yfinance)."""
    result = yahoo.ingest(symbol, period=period, market=market)
    console.print(
        f"[green]prices_history[/] {result['symbol']} ({result['ticker']}) "
        f"rows={result['rows']} {result['first']} -> {result['last']}"
    )
    if benchmark:
        bench = yahoo.ingest_benchmark(market, period)
        console.print(f"[green]benchmark[/] {bench['symbol']} rows={bench['rows']}")


@ingest_app.command("benchmark")
def ingest_benchmark(
    market: str = typer.Option("IN"),
    period: str = typer.Option("2y"),
) -> None:
    """Refresh the market index used for relative strength."""
    result = yahoo.ingest_benchmark(market, period)
    console.print(
        f"[green]benchmark[/] {result['symbol']} rows={result['rows']} "
        f"{result['first']} -> {result['last']}"
    )


@ingest_app.command("nse")
def ingest_nse(
    symbol: str = typer.Option(..., "--symbol", help="NSE symbol, e.g. SYMBOL"),
    years: int = typer.Option(6),
) -> None:
    """Indian annual fundamentals from NSE-filed Ind-AS XBRL."""
    try:
        result = nse_fundamentals.ingest(symbol, years)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]fundamentals[/] {result['symbol']} isin={result['isin']} "
        f"rows={result['rows']} years={result['years']} source={result['source']}"
    )
    if result["banks"]:
        console.print(f"[dim]{result['banks']} bank filing(s) parsed with the bank mapping[/]")
    for error in result["errors"]:
        console.print(f"  [yellow]![/] {error}")


@ingest_app.command("nse-universe")
def ingest_nse_universe(
    index: str = typer.Option("NIFTY 500"),
    years: int = typer.Option(6),
    limit: int = typer.Option(0, help="Max symbols this run (0 = all)"),
    retry_failed: bool = typer.Option(
        False, help="Re-attempt symbols that previously produced no facts"
    ),
) -> None:
    """Ind-AS XBRL fundamentals for every constituent of an index.

    Resumable: symbols that already have fundamentals are skipped, so this can
    be stopped and restarted without re-fetching.
    """
    frame = query(
        """
        SELECT upper(symbol) AS symbol FROM index_constituents
        WHERE upper(index_name) = ?
        ORDER BY symbol
        """,
        [index.upper()],
    )
    if frame.is_empty():
        console.print(
            f'[red]no constituents for {index}[/] — run `sm ingest regime --index "{index}"`'
        )
        raise typer.Exit(code=1)

    symbols = [row["symbol"] for row in frame.to_dicts()]
    done_frame = query("SELECT DISTINCT upper(symbol) AS symbol FROM fundamentals")
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    failed_path = Path("data") / "nse_fundamentals_failed.txt"
    failed = set()
    if failed_path.exists():
        failed = {
            line.strip()
            for line in failed_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }

    todo = [s for s in symbols if s not in done]
    if not retry_failed:
        todo = [s for s in todo if s not in failed]
    if limit:
        todo = todo[:limit]

    console.print(
        f"[green]{index}[/] {len(symbols)} constituents · "
        f"already scored {len(done & set(symbols))} · this run {len(todo)}"
    )

    loaded, new_failed = 0, []
    for position, symbol in enumerate(todo, start=1):
        try:
            result = nse_fundamentals.ingest(symbol, years)
            loaded += 1
            console.print(
                f"  [{position}/{len(todo)}] {symbol} rows={result['rows']}",
                highlight=False,
            )
        except Exception as exc:  # noqa: BLE001 - bad filings are common
            new_failed.append(symbol)
            console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")

    all_failed = failed | set(new_failed)
    failed_path.parent.mkdir(parents=True, exist_ok=True)
    failed_path.write_text("\n".join(sorted(all_failed)), encoding="utf-8")

    console.print(
        f"[green]done[/] loaded {loaded}/{len(todo)} · failed {len(new_failed)} "
        f"(logged to {failed_path})"
    )


@app.command()
def fundamentals(
    isin: str | None = typer.Option(None, help="e.g. CIK:0000320193 or INE009A01021"),
    symbol: str | None = typer.Option(None, help="NSE symbol, e.g. SYMBOL"),
    limit: int = typer.Option(6),
) -> None:
    """Annual fundamentals with ratios and growth."""
    if not isin and not symbol:
        raise typer.BadParameter("pass --isin or --symbol")
    rows = fundamental_engine.summary(isin=isin, symbol=symbol)[-limit:]
    label = isin or (symbol or "").upper()
    if not rows:
        console.print(
            f"[yellow]no fundamentals for {label}[/] — run `sm ingest nse` or `sm ingest edgar`"
        )
        return
    table = Table(title=label, pad_edge=False)
    for column, justify in (
        ("FY", "left"),
        ("revenue", "right"),
        ("net", "right"),
        ("op%", "right"),
        ("ROE%", "right"),
        ("D/E", "right"),
        ("CFO/NI", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    is_inr = any((row.get("currency") or "").upper() == "INR" for row in rows)
    divisor = 1e7 if is_inr else 1e6
    unit = "cr" if is_inr else "M"

    for row in rows:
        table.add_row(
            f"{row['fiscal_year'] or row['period_end']}",
            f"{(row['revenue'] or 0) / divisor:,.0f}{unit}",
            f"{(row['net_income'] or 0) / divisor:,.0f}{unit}",
            f"{row['operating_margin']:.1f}" if row["operating_margin"] is not None else "-",
            f"{row['roe']:.1f}" if row["roe"] is not None else "-",
            f"{row['debt_to_equity']:.2f}" if row["debt_to_equity"] is not None else "-",
            f"{row['cfo_to_net_income']:.2f}" if row["cfo_to_net_income"] is not None else "-",
        )
    console.print(table)
    tail = rows[-1]
    if tail.get("revenue_cagr") is not None:
        console.print(
            f"[dim]revenue CAGR {tail['revenue_cagr']:.1f}% · EPS CAGR {tail['eps_cagr']:.1f}%[/]"
            if tail.get("eps_cagr") is not None
            else f"[dim]revenue CAGR {tail['revenue_cagr']:.1f}%[/]"
        )


@app.command()
def technical(
    symbol: str = typer.Option(..., "--symbol"),
    benchmark: str | None = typer.Option(None),
    market: str = typer.Option("IN"),
) -> None:
    """Technical state and score for one instrument."""
    try:
        result = technical_scoring.run(symbol, benchmark, market=market)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    if not result:
        console.print("[yellow]no result[/]")
        return

    table = Table(title=f"technical · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")

    def pct(value: float | None) -> str:
        return f"{value * 100:+.1f}%" if value is not None else "-"

    table.add_row("composite", f"{result['composite']:.0f}")
    table.add_row("trend", f"{result['trend']:.0f}")
    table.add_row("momentum", f"{result['momentum']:.0f}")
    table.add_row(
        "relative strength",
        f"{result['relative_strength']:.0f}" if result["relative_strength"] is not None else "-",
    )
    table.add_row("volume", f"{result['volume']:.0f}" if result["volume"] is not None else "-")
    table.add_row(
        "structure", f"{result['structure']:.0f}" if result["structure"] is not None else "-"
    )
    table.add_row(
        "volatility", f"{result['volatility']:.0f}" if result["volatility"] is not None else "-"
    )
    table.add_row("close", f"{result['close']:,.2f}")
    table.add_row("RSI(14)", f"{result['rsi']:.1f}" if result["rsi"] is not None else "-")
    table.add_row("ATR%", f"{result['atr_pct']:.2f}" if result["atr_pct"] is not None else "-")
    table.add_row(
        "3m / 6m / 12m",
        f"{pct(result['ret_3m'])} / {pct(result['ret_6m'])} / {pct(result['ret_12m'])}",
    )
    table.add_row("50 / 200 DMA", f"{result['above_50dma']} / {result['above_200dma']}")
    console.print(table)
    console.print("[dim]Technical state only. Not a recommendation.[/]")


@app.command()
def score(
    symbols: str | None = typer.Option(None, help="Comma-separated symbols"),
    top: int = typer.Option(25, help="Rows to display"),
    market: str = typer.Option("IN", help="IN | US | ALL"),
) -> None:
    """Fundamental quality score. Relative rank, not a buy/sell call."""
    wanted = [s.strip() for s in symbols.split(",")] if symbols else None
    currency = {"IN": "INR", "US": "USD"}.get(market.upper())
    rows = fundamental_scoring.run(wanted, currency)
    if not rows:
        console.print("[yellow]no fundamentals[/] — run `sm ingest nse --symbol ...`")
        return

    def fmt(value: float | None, digits: int = 0) -> str:
        return f"{value:.{digits}f}" if value is not None else "-"

    table = Table(
        title=f"fundamental quality · {rows[0]['model']}",
        box=None,
        pad_edge=False,
    )
    for column, justify in (
        ("sym", "left"),
        ("tier", "center"),
        ("comp", "right"),
        ("prof", "right"),
        ("grw", "right"),
        ("BS", "right"),
        ("cash", "right"),
        ("val", "right"),
        ("ROE%", "right"),
        ("PE", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for row in rows[:top]:
        table.add_row(
            row["symbol"] or row["isin"],
            row["tier"],
            fmt(row["composite"]),
            fmt(row["profitability"]),
            fmt(row["growth"]),
            fmt(row["balance_sheet"]),
            fmt(row["cash_quality"]),
            fmt(row["valuation"]),
            fmt(row["roe"], 1),
            fmt(row["pe"]),
        )
    console.print(table)
    console.print("[dim]Relative quality ranks within the warehouse. Not investment advice.[/]")
    stale = sum(1 for row in rows if row["stale_valuation"])
    if stale:
        console.print(
            f"[dim]{stale} PE(s) use a filing older than 18 months; they are "
            "kept and marked rather than dropped.[/]"
        )


SCREEN_CAVEAT = (
    "[dim]Triage only. These ranks have not been shown to predict returns: "
    "walk-forward IC was negative for the technical ranker and decayed to zero "
    "for the fundamental one. Use this to decide what to research, not what to buy.[/]"
)

HIGH_RISK_CAVEAT = (
    "[dim]High-risk sleeve. No fundamentals means no valuation anchor; wide "
    "drawdowns and thin liquidity are normal here. Position ceilings used by this "
    f"tool: {highrisk_engine.MAX_SINGLE_WEIGHT:.0%} per name, "
    f"{highrisk_engine.MAX_SLEEVE_WEIGHT:.0%} of the portfolio for the whole sleeve. "
    "Policy linkage is not evidence of any politician's ownership.[/]"
)


def _print_highrisk(rows: list[dict], title: str, note: str = HIGH_RISK_CAVEAT) -> None:
    if not rows:
        console.print("[yellow]no rows[/]")
        return
    table = Table(title=title, box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("tier", "center"),
        ("qual", "right"),
        ("PE", "right"),
        ("vol", "right"),
        ("maxDD", "right"),
        ("flags", "left"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    for row in rows:
        flags = list(row.get("flags") or [])
        if row.get("held"):
            flags.append("held")
        table.add_row(
            row["symbol"],
            row.get("tier") or "-",
            f"{row['composite']:.0f}" if row.get("composite") is not None else "-",
            f"{row['pe']:.0f}" if row.get("pe") is not None else "-",
            f"{row['vol_1y'] * 100:.0f}%" if row.get("vol_1y") is not None else "-",
            f"{row['max_dd_1y'] * 100:.0f}%" if row.get("max_dd_1y") is not None else "-",
            ", ".join(flags)[:30],
        )
    console.print(table)
    console.print(note)


@app.command()
def screen(
    market: str = typer.Option("IN", help="IN | US"),
    sleeve: str = typer.Option(
        "equity",
        help="equity | funds | commodities | niche | startup | policy | congress",
    ),
    limit: int = typer.Option(20, help="Rows to display"),
    min_composite: float = typer.Option(
        screen_engine.DEFAULT_MIN_COMPOSITE, help="Minimum quality composite"
    ),
    above_200dma: bool = typer.Option(
        False, "--above-200dma", help="Only names trading above the 200-day mean"
    ),
    max_pe: float | None = typer.Option(None, help="Cap on PE"),
    exclude_held: bool = typer.Option(False, "--exclude-held", help="Hide names already held"),
    category: str | None = typer.Option(
        None, help="Fund category filter, e.g. 'flexi cap' or 'index'"
    ),
) -> None:
    """Ranked candidate list with the evidence behind each name."""
    sleeve = sleeve.lower()
    if sleeve == "funds":
        rows = screen_engine.funds(limit, category)
        if not rows:
            console.print("[yellow]no fund scores[/] — run `sm mf-score`")
            return
        table = Table(title="fund shortlist", box=None, pad_edge=False)
        for column, justify, width in (
            ("fund", "left", 30),
            ("1y", "right", 5),
            ("3y", "right", 5),
            ("maxDD", "right", 6),
            ("score", "right", 5),
            ("note", "left", 16),
        ):
            table.add_column(column, justify=justify, no_wrap=True, width=width)
        for row in rows:
            table.add_row(
                (row["scheme_name"] or row["scheme_code"])[:30],
                f"{row['cagr_1y'] * 100:+.0f}%" if row["cagr_1y"] is not None else "-",
                f"{row['cagr_3y'] * 100:+.0f}%" if row["cagr_3y"] is not None else "-",
                f"{row['max_dd'] * 100:.0f}%" if row["max_dd"] is not None else "-",
                f"{row['score']:.0f}" if row["score"] is not None else "-",
                row["note"][:16],
            )
        console.print(table)
        console.print(
            "[dim]Funds are ranked on realised return, Sharpe, drawdown and "
            "downside capture. Past return is not a forecast; the actionable part "
            "is the duplication and cost note, not the score.[/]"
        )
        return

    if sleeve == "commodities":
        rows = screen_engine.commodities()
        table = Table(title="commodity trackers", box=None, pad_edge=False)
        for column, justify in (
            ("sym", "left"),
            ("name", "left"),
            ("kind", "left"),
            ("last", "right"),
            ("vs200", "right"),
            ("1y", "right"),
            ("note", "left"),
        ):
            table.add_column(column, justify=justify, no_wrap=False)
        for row in rows:
            table.add_row(
                row["symbol"],
                row["name"][:28],
                row["kind"],
                f"{row['close']:,.1f}" if row.get("close") is not None else "-",
                f"{row['dist_sma200'] * 100:+.0f}%" if row.get("dist_sma200") is not None else "-",
                f"{row['ret_1y'] * 100:+.0f}%" if row.get("ret_1y") is not None else "-",
                row["note"],
            )
        console.print(table)
        console.print(
            "[dim]Commodities have no fundamentals. This is price position only, "
            "for rebalancing decisions — not a forecast of the metal.[/]"
        )
        return

    if sleeve in {"niche", "startup", "policy", "congress"}:
        try:
            if sleeve == "niche":
                rows = highrisk_engine.niche(limit)
                _print_highrisk(rows, f"niche · small & mid cap · {len(rows)}")
            elif sleeve == "startup":
                rows = highrisk_engine.startups(limit)
                _print_highrisk(rows, f"listed startups · {len(rows)}")
            elif sleeve == "policy":
                rows = highrisk_engine.policy_linked(market, limit)
                _print_highrisk(rows, f"policy-linked · {market.upper()} · {len(rows)}")
            else:
                rows = highrisk_engine.congress_flow(limit=limit)
                if not rows:
                    console.print(
                        "[yellow]no congressional trades[/] — run "
                        "`sm ingest congress --ticker US_SYMBOL`"
                    )
                    return
                table = Table(title="congressional flow · US", box=None, pad_edge=False)
                for column, justify in (
                    ("sym", "left"),
                    ("buys", "right"),
                    ("sells", "right"),
                    ("bought$", "right"),
                    ("sold$", "right"),
                    ("net$", "right"),
                    ("flags", "left"),
                ):
                    table.add_column(column, justify=justify, no_wrap=True)
                for row in rows:
                    table.add_row(
                        row["symbol"],
                        str(row["buys"]),
                        str(row["sells"]),
                        f"{row['bought']:,.0f}",
                        f"{row['sold']:,.0f}",
                        f"{row['net']:+,.0f}",
                        ", ".join(row["flags"]),
                    )
                console.print(table)
                console.print(
                    "[dim]Disclosed congressional trades, amounts are the top of "
                    "the reported range. Disclosure lags the trade by up to 45 "
                    "days; this is context, not a signal.[/]"
                )
        except ValueError as exc:
            console.print(f"[yellow]{exc}[/]")
        return

    try:
        rows = screen_engine.equities(
            market=market,
            min_composite=min_composite,
            limit=limit,
            require_above_200dma=above_200dma,
            include_held=not exclude_held,
            max_pe=max_pe,
        )
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/]")
        return
    if not rows:
        console.print("[yellow]no names passed the filters[/]")
        return

    table = Table(title=f"{market.upper()} screen · {len(rows)} names", box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("industry", "left"),
        ("tier", "center"),
        ("qual", "right"),
        ("val", "right"),
        ("ROE%", "right"),
        ("PE", "right"),
        ("1y", "right"),
        ("vs200", "right"),
        ("pol", "right"),
        ("", "left"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    for row in rows:
        table.add_row(
            row["symbol"],
            (row["industry"] or "-")[:20],
            row["tier"],
            f"{row['composite']:.0f}",
            f"{row['valuation']:.0f}" if row["valuation"] is not None else "-",
            f"{row['roe']:.0f}" if row["roe"] is not None else "-",
            f"{row['pe']:.0f}{'*' if row.get('stale_valuation') else ''}"
            if row["pe"] is not None
            else "-",
            f"{row['ret_1y'] * 100:+.0f}%" if row["ret_1y"] is not None else "-",
            f"{row['dist_sma200'] * 100:+.0f}%" if row["dist_sma200"] is not None else "-",
            str(row["policy_events"] or "-"),
            "held" if row["held"] else "",
        )
    console.print(table)
    console.print(SCREEN_CAVEAT)
    if any(row.get("stale_valuation") for row in rows):
        console.print(
            "[dim]* PE uses the latest filed EPS. This feed carries no Indian "
            "annual filings newer than FY2024, so the multiple is real but old.[/]"
        )

    console.print("\n[bold]Why these names[/]")
    for row in rows[:10]:
        console.print(f"  [cyan]{row['symbol']}[/] {row['reason']}")


@app.command()
def brief(limit: int = typer.Option(12, help="Names per market")) -> None:
    """Write a full research note to reports/research_YYYY-MM-DD.md."""
    path = brief_engine.build(limit)
    console.print(f"[green]research note[/] {path}")
    console.print(
        "[dim]Contains India and US candidates, funds, commodities, regime and "
        "macro, with the coverage limits stated up front.[/]"
    )


@app.command()
def coverage() -> None:
    """How much of each universe actually has prices and fundamentals."""
    stats = screen_engine.coverage()
    table = Table(title="data coverage", box=None, pad_edge=False)
    table.add_column("market")
    table.add_column("priced", justify="right")
    table.add_column("scored", justify="right")
    table.add_column("nifty500", justify="right")
    for market, row in stats.items():
        table.add_row(
            market,
            f"{row['priced_symbols']:,}",
            f"{row['scored_symbols']:,}",
            f"{row['nifty500_constituents']:,}" if market == "IN" else "-",
        )
    console.print(table)
    console.print(
        "[dim]Scored symbols are the only ones that can appear in `sm screen`. "
        "Widen it with `sm ingest nse` / `sm ingest edgar`.[/]"
    )


@app.command()
def events(
    days: int = typer.Option(30, help="Look back this many days"),
    upcoming: int = typer.Option(0, help="Instead, show the next N days"),
    market: str | None = typer.Option(None, help="IN | US"),
) -> None:
    """Dated event log: what happened, or what is scheduled."""
    if upcoming:
        rows = events_engine.upcoming(upcoming)
        rows = sorted(rows, key=lambda row: (events_engine.priority(row), row["event_date"]))
        title = f"upcoming events · next {upcoming} days"
    else:
        rows = events_engine.recent(days, market)
        rows = sorted(
            rows,
            key=lambda row: (
                events_engine.priority(row),
                -row["event_date"].toordinal(),
            ),
        )
        title = f"events · last {days} days"
    if not rows:
        console.print(
            "[yellow]no events[/] — run `sm ingest events` to sync macro/policy, "
            "or `sm ingest announcements --symbol X`"
        )
        return

    table = Table(title=title, box=None, pad_edge=False)
    for column, justify, width in (
        ("date", "left", 10),
        ("category", "left", 12),
        ("type", "left", 12),
        ("sym", "left", 9),
        ("title", "left", 30),
    ):
        table.add_column(column, justify=justify, no_wrap=True, width=width)
    for row in rows[:40]:
        day = row["event_date"]
        table.add_row(
            day.strftime("%y-%m-%d") if hasattr(day, "strftime") else str(day)[:10],
            (row.get("category") or "")[:12],
            (row.get("event_type") or "")[:12],
            row.get("symbol") or "-",
            (row.get("title") or "")[:30],
        )
    console.print(table)
    console.print(f"[dim]{len(rows)} events[/]")


@app.command("event-study")
def event_study(
    category: str | None = typer.Option(None, help="e.g. monetary_policy, policy"),
    event_type: str | None = typer.Option(None, help="e.g. mpc_decision, result"),
    window: int = typer.Option(1, help="Event-window trading days"),
    market: str = typer.Option("IN", help="Measure the reaction in IN or US"),
    exclude_confounded: bool = typer.Option(
        True,
        "--exclude-confounded/--include-confounded",
        help="Drop events with another event for the same stock within 5 days (default on)",
    ),
) -> None:
    """Base rate: what the market did after this kind of event."""
    try:
        result = events_engine.study(
            category=category,
            event_type=event_type,
            window=window,
            market=market,
            exclude_confounded=exclude_confounded,
        )
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/]")
        return

    label = event_type or category or "all events"
    table = Table(
        title=f"event study · {label} · {window}d · {result['market']}",
        box=None,
        pad_edge=False,
    )
    table.add_column("metric")
    table.add_column("value", justify="right")

    def pct(value: float | None) -> str:
        return f"{value * 100:+.2f}%" if value is not None else "-"

    def num(value: float | None) -> str:
        return f"{value:+.2f}" if value is not None else "-"

    table.add_row("events", str(result["events"]))
    table.add_row("independent units", str(result["units"]))
    table.add_row("confounded", str(result["confounded"]))
    if result.get("dropped"):
        table.add_row("outliers dropped", str(result["dropped"]))
    table.add_row("mean reaction", pct(result["mean_car"]))
    table.add_row("median reaction", pct(result["median_car"]))
    table.add_row(
        "hit rate", f"{result['hit_rate'] * 100:.0f}%" if result["hit_rate"] is not None else "-"
    )
    table.add_row("pooled t (naive)", num(result["pooled_t"]))
    table.add_row("cluster-robust t", num(result["t_cluster"]))
    table.add_row("BMP t", num(result["t_bmp"]))
    if result["unconditional"] is not None:
        table.add_row("unconditional drift", pct(result["unconditional"]))
    table.add_row("verdict", result["verdict"])
    console.print(table)
    console.print(
        "[dim]Base rate only. Units are independent stocks (or dates for market "
        "events), not event rows: pooling rows overstates significance. Fewer "
        f"than {events_engine.MIN_UNITS} units is not evidence.[/]"
    )


@app.command()
def react(
    symbol: str = typer.Argument(...),
    window: int = typer.Option(20, help="Event-window trading days"),
) -> None:
    """How this stock reacted to its own past events."""
    rows = events_engine.symbol_history(symbol, window)
    if not rows:
        console.print(f"[yellow]no events for {symbol.upper()}[/]")
        return

    table = Table(title=f"{symbol.upper()} · reactions over {window}d", box=None, pad_edge=False)
    for column, justify in (
        ("date", "left"),
        ("category", "left"),
        ("car", "right"),
        ("raw", "right"),
        ("bench", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    by_category: dict[str, list[float]] = {}
    for item in rows:
        event, measured = item["event"], item["reaction"]
        if measured is None:
            continue
        by_category.setdefault(event.get("category") or "other", []).append(measured["car"])
        table.add_row(
            str(event["event_date"]),
            (event.get("category") or "")[:14],
            f"{measured['car'] * 100:+.1f}%",
            f"{measured['raw'] * 100:+.1f}%",
            f"{measured['benchmark'] * 100:+.1f}%",
        )
    console.print(table)

    if by_category:
        summary = Table(title="by category", box=None, pad_edge=False)
        summary.add_column("category")
        summary.add_column("n", justify="right")
        summary.add_column("mean CAR", justify="right")
        for name, values in sorted(by_category.items()):
            mean = sum(values) / len(values)
            summary.add_row(name, str(len(values)), f"{mean * 100:+.1f}%")
        console.print(summary)
    console.print(
        "[dim]CAR is the return net of what Nifty predicted for this stock. "
        "Small n: read it as history, not as an edge.[/]"
    )


@app.command()
def history(
    symbol: str = typer.Argument(...),
    limit: int = typer.Option(20),
) -> None:
    """Timeline of events for one symbol, past and scheduled."""
    rows = query(
        """
        SELECT event_date, category, event_type, title, source
        FROM events WHERE upper(symbol) = ?
        ORDER BY event_date DESC LIMIT ?
        """,
        [symbol.upper(), limit * 3],
    )
    if rows.is_empty():
        console.print(f"[yellow]no events for {symbol.upper()}[/]")
        return
    items = events_engine.dedupe_by_date(rows.to_dicts(), limit)
    table = Table(title=f"{symbol.upper()} · event history", box=None, pad_edge=False)
    for column, width in (("date", 10), ("category", 11), ("type", 14), ("title", 34)):
        table.add_column(column, no_wrap=True, width=width)
    for row in items:
        day = row["event_date"]
        table.add_row(
            day.strftime("%y-%m-%d") if hasattr(day, "strftime") else str(day)[:10],
            (row.get("category") or "")[:11],
            (row.get("event_type") or "")[:14],
            (row.get("title") or "")[:34],
        )
    console.print(table)


@app.command("event-add")
def event_add(
    date: str = typer.Option(..., "--date", help="YYYY-MM-DD"),
    title: str = typer.Option(..., "--title"),
    category: str = typer.Option("geopolitics"),
    event_type: str = typer.Option("event"),
    symbol: str | None = typer.Option(None, help="Omit for a market-wide event"),
    market: str = typer.Option("IN"),
    detail: str | None = typer.Option(None),
    source_url: str | None = typer.Option(None),
) -> None:
    """Add one dated event by hand (no free feed exists for geopolitics)."""
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        console.print("[red]date must be YYYY-MM-DD[/]")
        raise typer.Exit(code=1) from None
    event_id = events_engine.add_event(
        day,
        category,
        event_type,
        title,
        symbol=symbol,
        market=market,
        detail=detail,
        source="manual",
        source_url=source_url,
    )
    console.print(f"[green]event[/] {event_id} · {day} · {title[:60]}")


REGIME_GUIDANCE = {
    "risk_on": "Normal deployment; add on strength.",
    "neutral": "Selective; half-size new positions.",
    "risk_off": "Cap new deployment at 50%; tighten stops.",
    "crisis": "Defend: raise cash, no new positions.",
    "unknown": "Insufficient data.",
}


def _print_regime(result: dict, label: str = "nifty") -> None:
    table = Table(title=f"market regime · {result['state']}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
    close = result.get("nifty_close") or result.get("index_close")
    table.add_row(label, f"{close:,.0f}")
    table.add_row("50 / 200 DMA", f"{result['sma50']:,.0f} / {result['sma200']:,.0f}")
    table.add_row("drawdown 52w", f"{result['drawdown_52w'] * 100:.1f}%")
    table.add_row("vix", f"{result['vix']:.2f}" if result["vix"] is not None else "-")
    table.add_row(
        "vix percentile",
        f"{result['vix_percentile']:.0f}" if result["vix_percentile"] is not None else "-",
    )
    table.add_row(
        "breadth >200dma",
        f"{result['breadth']:.0f}% of {result['breadth_n']}"
        if result["breadth"] is not None
        else "-",
    )
    table.add_row("guidance", REGIME_GUIDANCE.get(result["state"], ""))
    console.print(table)
    console.print("[dim]Regime sizes risk and deployment speed. It does not pick stocks.[/]")


@ingest_app.command("constituents")
def ingest_constituents(index: str = typer.Option("NIFTY 500")) -> None:
    """Store an index constituent list, without downloading prices."""
    try:
        rows = indices.constituents(index)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    stored = indices.store(index, rows)
    console.print(f"[green]constituents[/] {index}: {stored}")
    console.print(
        f'[dim]Next: `uv run python scripts\\ingest_universe_prices.py "{index}" 3y IN`[/]'
    )


@ingest_app.command("regime")
def ingest_regime(
    index: str = typer.Option("NIFTY 50"),
    period: str = typer.Option("2y"),
    limit: int = typer.Option(0, help="Limit constituents (0 = all)"),
) -> None:
    """Refresh constituents, index/VIX history, and the regime state."""
    rows = indices.constituents(index)
    stored = indices.store(index, rows)
    console.print(f"[green]constituents[/] {index}: {stored}")

    for symbol in ("^NSEI", "^INDIAVIX"):
        result = yahoo.ingest(symbol, period=period)
        console.print(f"[green]{symbol}[/] rows={result['rows']}")

    symbols = [row["symbol"] for row in rows]
    if limit:
        symbols = symbols[:limit]
    with console.status(f"batch prices for {len(symbols)} constituents..."):
        batch = yahoo.ingest_many(symbols, period=period)
    console.print(
        f"[green]constituent prices[/] loaded={batch['loaded']}/{batch['requested']} "
        f"rows={batch['rows']}"
    )

    _print_regime(regime_engine.run())


@ingest_app.command("macro")
def ingest_macro(period: str = typer.Option("2y")) -> None:
    """US 10Y, dollar index, Brent, USD/INR."""
    try:
        result = macro_connector.ingest(period)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]macro_daily[/] rows={result['rows']} {result['series']}")


@ingest_app.command("insider")
def ingest_insider(symbol: str = typer.Option(..., "--symbol")) -> None:
    """Insider/promoter disclosures for one symbol."""
    try:
        result = insider_connector.ingest(symbol)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]insider_trades[/] {result['symbol']} rows={result['rows']}")


@ingest_app.command("events")
def ingest_events() -> None:
    """Fold macro and policy events into the unified event log."""
    result = events_engine.sync_from_existing()
    console.print(f"[green]events[/] synced {result['rows']} rows")


@ingest_app.command("announcements")
def ingest_announcements(
    symbol: str = typer.Option(..., "--symbol"),
    days: int = typer.Option(180),
) -> None:
    """NSE corporate announcements for one symbol, into the event log."""
    try:
        result = nse_events_connector.ingest_announcements(symbol, days)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]events[/] {result['symbol']} announcements={result['rows']} "
        f"(found {result['found']})"
    )
    if result["categories"]:
        console.print(f"[dim]categories: {', '.join(result['categories'])}[/]")


@ingest_app.command("announcements-universe")
def ingest_announcements_universe(
    index: str = typer.Option("NIFTY 500"),
    days: int = typer.Option(365),
    limit: int = typer.Option(0, help="Max symbols this run (0 = all)"),
    include_holdings: bool = typer.Option(True, help="Also fetch held symbols"),
) -> None:
    """NSE announcements for every constituent of an index. Resumable."""
    frame = query(
        """
        SELECT upper(symbol) AS symbol FROM index_constituents
        WHERE upper(index_name) = ?
        """,
        [index.upper()],
    )
    symbols = [row["symbol"] for row in frame.to_dicts()] if not frame.is_empty() else []
    if include_holdings:
        held = query("SELECT DISTINCT upper(symbol) AS symbol FROM lots WHERE remaining > 1e-9")
        if not held.is_empty():
            symbols += [row["symbol"] for row in held.to_dicts()]
    symbols = sorted(set(symbols))
    if not symbols:
        console.print(f"[red]no symbols for {index}[/]")
        raise typer.Exit(code=1)

    done_frame = query(
        "SELECT DISTINCT upper(symbol) AS symbol FROM events WHERE event_id LIKE 'ann:%'"
    )
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    todo = [symbol for symbol in symbols if symbol not in done]
    if limit:
        todo = todo[:limit]

    console.print(
        f"[green]{index}[/] {len(symbols)} symbols · already fetched "
        f"{len(done & set(symbols))} · this run {len(todo)}"
    )

    total, loaded, empty, failed = 0, 0, [], []
    for position, symbol in enumerate(todo, start=1):
        try:
            result = nse_events_connector.ingest_announcements(symbol, days)
            total += result["rows"]
            if result["rows"]:
                loaded += 1
            else:
                empty.append(symbol)
            console.print(
                f"  [{position}/{len(todo)}] {symbol} rows={result['rows']}",
                highlight=False,
            )
        except Exception as exc:  # noqa: BLE001 - NSE rejects individual names
            failed.append(symbol)
            console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")
        time.sleep(0.25)

    console.print(
        f"[green]done[/] symbols with announcements {loaded} · rows {total} · "
        f"empty {len(empty)} · failed {len(failed)}"
    )


@ingest_app.command("news-universe")
def ingest_news_universe(
    index: str = typer.Option("NIFTY 500"),
    days: int = typer.Option(7),
    limit: int = typer.Option(0, help="Max symbols this run (0 = all)"),
) -> None:
    """Headlines plus persisted sentiment for an index. Resumable by date."""
    symbols = _universe_symbols(index, include_holdings=True)
    if not symbols:
        console.print(f"[red]no symbols for {index}[/]")
        raise typer.Exit(code=1)

    done_frame = query(
        "SELECT DISTINCT upper(symbol) AS symbol FROM sentiment_daily WHERE as_of >= current_date - 3"
    )
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    todo = [symbol for symbol in symbols if symbol not in done]
    if limit:
        todo = todo[:limit]
    console.print(
        f"[green]{index}[/] {len(symbols)} symbols · fresh {len(done & set(symbols))} "
        f"· this run {len(todo)}"
    )

    total, loaded, empty, failed = 0, 0, [], []
    for position, symbol in enumerate(todo, start=1):
        try:
            company = _company_name(symbol)
            items = news_connector.fetch_symbol(symbol, company, days)
            total += news_connector.store(items)
            sentiment_engine.summarize(symbol, days=days)
            if items:
                loaded += 1
            else:
                empty.append(symbol)
            console.print(
                f"  [{position}/{len(todo)}] {symbol} items={len(items)}",
                highlight=False,
            )
        except Exception as exc:  # noqa: BLE001 - individual feeds fail
            failed.append(symbol)
            console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")
        time.sleep(0.25)

    console.print(
        f"[green]done[/] symbols with news {loaded} · items {total} · "
        f"empty {len(empty)} · failed {len(failed)}"
    )


@ingest_app.command("congress-universe")
def ingest_congress_universe(
    index: str = typer.Option("S&P 500"),
    limit: int = typer.Option(80, help="Max tickers this run (0 = all)"),
    delay: float = typer.Option(6.0, help="Seconds between requests"),
) -> None:
    """Disclosed US congressional trades across the S&P 500. Resumable.

    The free source rate-limits aggressively (~25 requests, then 429), so this
    paces requests and stops cleanly when the quota runs out rather than
    burning through the list.
    """
    symbols = _universe_symbols(index, include_holdings=True)
    if not symbols:
        console.print(f"[red]no symbols for {index}[/]")
        raise typer.Exit(code=1)

    done_frame = query("SELECT DISTINCT upper(ticker) AS symbol FROM congress_trades")
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    held = query("SELECT DISTINCT upper(symbol) AS symbol FROM us_positions WHERE quantity > 0")
    held_set = {row["symbol"] for row in held.to_dicts()} if not held.is_empty() else set()

    todo = [symbol for symbol in symbols if symbol not in done]
    # Holdings first: if the quota runs out, we still covered what we own.
    todo.sort(key=lambda symbol: (symbol not in held_set, symbol))
    if limit:
        todo = todo[:limit]
    console.print(
        f"[green]{index}[/] {len(symbols)} tickers · already fetched "
        f"{len(done & set(symbols))} · this run {len(todo)}"
    )

    total, loaded, empty, failed, quota_hit = 0, 0, [], [], False
    for position, ticker in enumerate(todo, start=1):
        result = None
        for attempt in (1, 2):
            try:
                result = congress_connector.ingest(ticker, limit=100)
                break
            except Exception as exc:  # noqa: BLE001
                text = str(exc)
                if "429" in text and attempt == 1:
                    console.print(
                        f"  [{position}/{len(todo)}] {ticker} rate-limited, waiting 60s",
                        highlight=False,
                    )
                    time.sleep(60)
                    continue
                if "429" in text:
                    quota_hit = True
                    break
                failed.append(ticker)
                console.print(f"  [{position}/{len(todo)}] {ticker} [yellow]skip[/] {exc}")
                break
        if quota_hit:
            console.print("[yellow]quota exhausted[/] — rerun later; fetched symbols are kept")
            break
        if result is None:
            time.sleep(delay)
            continue
        total += result["rows"]
        if result["rows"]:
            loaded += 1
        else:
            empty.append(ticker)
        console.print(
            f"  [{position}/{len(todo)}] {ticker} trades={result['rows']}",
            highlight=False,
        )
        time.sleep(delay)

    console.print(
        f"[green]done[/] tickers with trades {loaded} · rows {total} · "
        f"empty {len(empty)} · failed {len(failed)}" + (" · stopped on quota" if quota_hit else "")
    )


@ingest_app.command("awards-universe")
def ingest_awards_universe(
    years: int = typer.Option(3),
    limit: int = typer.Option(0, help="Max companies this run (0 = all)"),
    held_only: bool = typer.Option(False, help="Only companies you hold"),
) -> None:
    """US federal awards for S&P 500 companies (or just holdings)."""
    rows = query(
        """
        SELECT upper(symbol) AS symbol, any_value(company) AS company
        FROM index_constituents
        WHERE upper(index_name) = 'S&P 500'
        GROUP BY upper(symbol)
        """
    )
    companies = rows.to_dicts() if not rows.is_empty() else []
    if held_only:
        held = query("SELECT DISTINCT upper(symbol) AS symbol FROM us_positions WHERE quantity > 0")
        held_set = {row["symbol"] for row in held.to_dicts()} if not held.is_empty() else set()
        companies = [row for row in companies if row["symbol"] in held_set]
    if not companies:
        console.print("[red]no companies[/] — run `sm ingest us-universe` first")
        raise typer.Exit(code=1)

    done_frame = query("SELECT DISTINCT upper(symbol) AS symbol FROM govt_awards")
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    todo = [row for row in companies if row["symbol"] not in done]
    if limit:
        todo = todo[:limit]
    console.print(
        f"[green]S&P 500[/] {len(companies)} companies · already fetched "
        f"{len(done & {row['symbol'] for row in companies})} · this run {len(todo)}"
    )

    total, loaded, empty, failed = 0, 0, [], []
    for position, row in enumerate(todo, start=1):
        symbol = row["symbol"]
        recipient = row.get("company") or symbol
        try:
            result = usaspending_connector.ingest(symbol, recipient, years, 100)
            total += result["rows"]
            if result["rows"]:
                loaded += 1
            else:
                empty.append(symbol)
            console.print(
                f"  [{position}/{len(todo)}] {symbol} awards={result['rows']}",
                highlight=False,
            )
        except Exception as exc:  # noqa: BLE001
            failed.append(symbol)
            console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")
        time.sleep(1.0)

    console.print(
        f"[green]done[/] companies with awards {loaded} · rows {total} · "
        f"empty {len(empty)} · failed {len(failed)}"
    )


@ingest_app.command("event-calendar")
def ingest_event_calendar(days: int = typer.Option(60)) -> None:
    """Upcoming NSE board meetings, into the event log."""
    try:
        result = nse_events_connector.ingest_calendar(days)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]events[/] calendar rows={result['rows']} "
        f"over the next {result['window_days']} days"
    )


@ingest_app.command("insider-universe")
def ingest_insider_universe(
    index: str = typer.Option("NIFTY 500"),
    limit: int = typer.Option(0, help="Max symbols this run (0 = all)"),
    retry_empty: bool = typer.Option(
        False, help="Re-fetch symbols that previously returned no disclosures"
    ),
) -> None:
    """Promoter/insider PIT disclosures for every constituent of an index.

    Resumable: symbols that already have disclosures are skipped.
    """
    frame = query(
        """
        SELECT upper(symbol) AS symbol FROM index_constituents
        WHERE upper(index_name) = ? ORDER BY symbol
        """,
        [index.upper()],
    )
    if frame.is_empty():
        console.print(f"[red]no constituents for {index}[/]")
        raise typer.Exit(code=1)
    symbols = [row["symbol"] for row in frame.to_dicts()]

    done_frame = query("SELECT DISTINCT upper(symbol) AS symbol FROM insider_trades")
    done = {row["symbol"] for row in done_frame.to_dicts()} if not done_frame.is_empty() else set()
    empty_path = Path("data") / "insider_empty.txt"
    empty = set()
    if empty_path.exists():
        empty = {
            line.strip()
            for line in empty_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }

    todo = [symbol for symbol in symbols if symbol not in done]
    if not retry_empty:
        todo = [symbol for symbol in todo if symbol not in empty]
    if limit:
        todo = todo[:limit]

    console.print(
        f"[green]{index}[/] {len(symbols)} constituents · "
        f"with disclosures {len(done & set(symbols))} · this run {len(todo)}"
    )

    loaded, rows_total, newly_empty, failed = 0, 0, [], []
    for position, symbol in enumerate(todo, start=1):
        try:
            result = insider_connector.ingest(symbol)
            rows_total += result["rows"]
            if result["rows"]:
                loaded += 1
            else:
                newly_empty.append(symbol)
            console.print(
                f"  [{position}/{len(todo)}] {symbol} rows={result['rows']}",
                highlight=False,
            )
        except Exception as exc:  # noqa: BLE001 - NSE can reject individual names
            failed.append(symbol)
            console.print(f"  [{position}/{len(todo)}] {symbol} [yellow]skip[/] {exc}")
        time.sleep(0.3)

    empty_path.parent.mkdir(parents=True, exist_ok=True)
    empty_path.write_text("\n".join(sorted(empty | set(newly_empty))), encoding="utf-8")
    console.print(
        f"[green]done[/] symbols with disclosures {loaded} · rows {rows_total} · "
        f"empty {len(newly_empty)} · failed {len(failed)}"
    )


@ingest_app.command("mf-universe")
def ingest_mf_universe(
    limit: int = typer.Option(400, help="Max schemes this run (0 = all)"),
    include_fof: bool = typer.Option(False, help="Include fund-of-fund schemes"),
) -> None:
    """NAV history for direct-growth equity schemes across the AMFI catalogue."""
    try:
        schemes = amfi.catalogue_schemes(include_fof)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]catalogue[/] {len(schemes)} direct-growth equity schemes")

    # A single NAV row is not history: the daily AMFI file seeds one row for
    # every scheme, so require a real series before treating a scheme as done.
    done_frame = query("SELECT scheme_code FROM mf_nav GROUP BY scheme_code HAVING count(*) >= 300")
    done = (
        {str(row["scheme_code"]) for row in done_frame.to_dicts()}
        if not done_frame.is_empty()
        else set()
    )
    todo = [item for item in schemes if item["scheme_code"] not in done]
    if limit:
        todo = todo[:limit]
    if not todo:
        console.print("[dim]all catalogue schemes already have history[/]")
        return

    console.print(f"fetching {len(todo)} schemes from mfapi…")
    try:
        result = mf_history.ingest([item["scheme_code"] for item in todo])
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]mf_nav[/] schemes={result['schemes']} rows={result['rows']:,}")
    for error in result["errors"][:5]:
        console.print(f"  [yellow]![/] {error}")


@ingest_app.command("mf-history")
def ingest_mf_history(
    schemes: str | None = typer.Option(None, help="Comma-separated scheme codes"),
) -> None:
    """Full NAV history per held scheme, from mfapi.in."""
    if schemes:
        codes = [item.strip() for item in schemes.split(",") if item.strip()]
    else:
        frame = query("SELECT DISTINCT scheme_code FROM mf_positions")
        codes = [row["scheme_code"] for row in frame.to_dicts()] if not frame.is_empty() else []
    if not codes:
        console.print("[yellow]no schemes[/] — import fund holdings first")
        raise typer.Exit(code=1)

    with console.status(f"NAV history for {len(codes)} schemes..."):
        try:
            result = mf_history.ingest(codes)
        except ValueError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(code=1) from exc
    console.print(f"[green]mf_nav[/] schemes={result['schemes']} rows={result['rows']:,}")
    for error in result["errors"][:5]:
        console.print(f"  [yellow]![/] {error}")


@app.command("mf-risk")
def mf_risk(
    single_cap: float = typer.Option(0.20),
    category_cap: float = typer.Option(0.60),
    max_funds: int = typer.Option(12),
) -> None:
    """Risk-based allocation across your mutual funds."""
    try:
        result = fund_allocation.build(single_cap, category_cap, max_funds)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    table = Table(title="fund sleeve · erc", box=None, pad_edge=False)
    for column, justify in (
        ("fund", "left"),
        ("cat", "left"),
        ("vol", "right"),
        ("tgt", "right"),
        ("value", "right"),
        ("Δ", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for row in result["funds"][:max_funds]:
        colour = "green" if row["delta"] >= 0 else "red"
        table.add_row(
            row["scheme_name"][:30],
            (row["category"] or "-")[:12],
            f"{row['vol'] * 100:.0f}" if row["vol"] is not None else "-",
            f"{row['target'] * 100:.0f}",
            f"{row['value']:,.0f}",
            f"[{colour}]{row['delta'] * 100:+.1f}[/]",
        )
    console.print(table)

    metrics = result["metrics"]
    console.print(
        f"funds ₹{result['total_value']:,.0f} · vol {metrics['vol'] * 100:.1f}% · "
        f"max drawdown {metrics['max_drawdown'] * 100:.1f}% · "
        f"effective N {metrics['effective_n']:.1f} · "
        f"top-5 {metrics['top5'] * 100:.0f}%"
    )

    for row in result["funds"]:
        if abs(row["delta"]) < 0.02:
            continue
        action = "BUY " if row["delta"] > 0 else "SELL"
        colour = "green" if row["delta"] > 0 else "red"
        amount = abs(row["delta"]) * result["total_value"]
        console.print(f"[{colour}]{action}[/] {row['scheme_name'][:40]} ₹{amount:,.0f}")

    if result["excluded"]:
        names = ", ".join(str(code) for code in result["excluded"])
        console.print(f"[yellow]excluded (no NAV history)[/] {names}")
    overlap_result = overlap_engine.build()
    for pair in overlap_result["pairs"]:
        if pair["overlap"] >= 0.8:
            console.print(
                f"[yellow]duplicate exposure[/] {pair['left_name']} ≈ "
                f"{pair['right_name']} ({pair['overlap'] * 100:.0f}%)"
            )

    console.print("[dim]Fund risk allocation only. No return forecast; no regime scalar.[/]")


@ingest_app.command("bhavcopy-range")
def ingest_bhavcopy_range(days: int = typer.Option(40, help="Trading days to backfill")) -> None:
    """Backfill daily bhavcopy for delivery-percentage trends."""
    today = dt.date.today()
    loaded = skipped = 0
    for offset in range(days * 2 + 5):
        if loaded >= days:
            break
        day = today - dt.timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        try:
            result = nse.ingest(day)
            loaded += 1
            console.print(f"  {day} rows={result['rows']:,}")
        except Exception:  # noqa: BLE001 - holidays and missing files
            skipped += 1
    console.print(f"[green]bhavcopy range[/] loaded={loaded} skipped={skipped}")


@app.command()
def insider(symbol: str = typer.Option(..., "--symbol")) -> None:
    """Promoter/insider activity summary."""
    result = insider_engine.summarize(symbol)
    table = Table(title=f"insider · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
    table.add_row("label", result["label"])
    table.add_row("buys / sells", f"{result['buys']} / {result['sells']}")
    table.add_row("net value", f"{result['net_value']:,.0f}")
    table.add_row(
        "promoter buys / sells",
        f"{result['promoter_buys']} / {result['promoter_sells']}",
    )
    table.add_row("cluster", "yes" if result["cluster"] else "no")
    console.print(table)

    for trade in result["trades"][:6]:
        console.print(
            f"  {trade['trade_date']} {trade['side']:<4} {trade['person'][:28]:<28} "
            f"{trade['quantity']:,.0f} sh · {trade['mode']}"
        )
    console.print(
        "[dim]ESOP and off-market transfers are counted but not treated as conviction.[/]"
    )


@app.command()
def delivery(symbol: str = typer.Option(..., "--symbol")) -> None:
    """Delivery-percentage trend for one symbol."""
    result = delivery_engine.summarize(symbol)
    table = Table(title=f"delivery · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("signal", result["signal"])
    table.add_row(
        "20d delivery",
        f"{result['delivery_short']:.1f}%" if result["delivery_short"] is not None else "-",
    )
    table.add_row(
        "prior 60d",
        f"{result['delivery_long']:.1f}%" if result["delivery_long"] is not None else "-",
    )
    table.add_row(
        "trend",
        f"{result['trend']:+.1f} pts" if result["trend"] is not None else "-",
    )
    table.add_row(
        "20d price",
        f"{result['price_change'] * 100:+.1f}%" if result["price_change"] is not None else "-",
    )
    table.add_row("sessions", str(result["days"]))
    console.print(table)


@app.command()
def macro() -> None:
    """Global macro stress and transmission into Indian sectors."""
    try:
        result = macro_engine.analyse()
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    table = Table(
        title=f"macro · {result['label']} · stress {result['stress']:.0f}",
        box=None,
        pad_edge=False,
    )
    table.add_column("series")
    table.add_column("value", justify="right")
    table.add_column("1m", justify="right")
    table.add_column("3m", justify="right")
    table.add_column("pctile", justify="right")

    for name, row in result["series"].items():
        absolute = name == "US10Y"
        change_1m = row["change_1m"]
        change_3m = row["change_3m"]
        table.add_row(
            name,
            f"{row['value']:.2f}",
            f"{change_1m * 100:+.0f}bp"
            if absolute and change_1m is not None
            else f"{change_1m * 100:+.1f}%"
            if change_1m is not None
            else "-",
            f"{change_3m * 100:+.0f}bp"
            if absolute and change_3m is not None
            else f"{change_3m * 100:+.1f}%"
            if change_3m is not None
            else "-",
            f"{row['percentile']:.0f}",
        )
    console.print(table)

    notes = macro_engine.transmission(result)
    if notes:
        for note in notes:
            colour = "green" if note["direction"] == "tailwind" else "red"
            console.print(
                f"[{colour}]{note['direction']}[/] · {note['reason']} · "
                f"{', '.join(note['industries'])}"
            )
    else:
        console.print("[dim]No material transmission thresholds breached.[/]")

    try:
        allocation = allocation_engine.build("NIFTY 50")
        betas = macro_engine.portfolio_beta(allocation["weights"])
    except Exception:  # noqa: BLE001
        betas = {}
    if betas:
        console.print(
            "[dim]portfolio beta: "
            + " · ".join(
                f"{name} {value:+.2f}" for name, value in betas.items() if value is not None
            )
            + "[/]"
        )

    console.print("[dim]Stress measures how unusual the move is, not where prices go next.[/]")
    try:
        context = alternatives.macro_context_summary(3650)
    except Exception:  # noqa: BLE001 — context is optional on older warehouses
        context = []
    if context:
        console.print(
            "[dim]imported context: "
            + " · ".join(f"{row['dimension']} {row['events']}" for row in context)
            + " · `sm macro-context`[/]"
        )


@ingest_app.command("bulk-block")
def ingest_bulk_block(days: int = typer.Option(30)) -> None:
    """NSE bulk and block deals into smart-money events."""
    try:
        result = bulk_block_connector.ingest(days)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]bulk/block[/] rows={result['rows']} "
        f"(bulk {result['bulk']}, block {result['block']})"
    )


@ingest_app.command("positioning")
def ingest_positioning(symbol: str = typer.Option("NIFTY")) -> None:
    """Nifty PCR from the option chain."""
    try:
        result = positioning_connector.ingest(symbol)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]positioning[/] {result['symbol']} PCR={result['pcr']:.3f} "
        f"expiry={result['expiry']}"
    )


@app.command()
def positioning() -> None:
    """Latest PCR and option positioning."""
    frame = query(
        "SELECT as_of, symbol, expiry, put_oi, call_oi, pcr FROM market_positioning ORDER BY as_of DESC LIMIT 1"
    )
    if frame.is_empty():
        console.print("[yellow]no positioning data[/] — run `sm ingest positioning`")
        return
    row = frame.to_dicts()[0]
    pcr = row["pcr"]
    label = (
        "fear"
        if pcr < 0.7
        else "neutral"
        if pcr < 1.0
        else "optimistic"
        if pcr < 1.3
        else "complacent"
    )
    table = Table(title=f"positioning · {row['symbol']}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("date", str(row["as_of"]))
    table.add_row("expiry", str(row["expiry"]))
    table.add_row("put OI", f"{row['put_oi']:,.0f}")
    table.add_row("call OI", f"{row['call_oi']:,.0f}")
    table.add_row("PCR", f"{pcr:.3f} ({label})")
    console.print(table)
    console.print(
        "[dim]Participant-wise OI is not available in this feed. PCR is the option-chain OI ratio.[/]"
    )


@ingest_app.command("flows")
def ingest_flows() -> None:
    """Latest FII/DII cash-market activity."""
    try:
        result = flows_connector.ingest()
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]flows_daily[/] rows={result['rows']} date={result['date']}")


@app.command()
def flows() -> None:
    """FII/DII positioning. Neutral until enough history accumulates."""
    snap = flows_engine.snapshot()
    if snap["latest_date"] is None:
        console.print("[yellow]no flow data[/] — run `sm ingest flows`")
        return

    table = Table(title="FII / DII cash", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")

    def crore(value: float | None) -> str:
        return f"{value:,.0f} cr" if value is not None else "-"

    table.add_row("latest session", str(snap["latest_date"]))
    table.add_row("FII net", crore(snap["fii_latest"]))
    table.add_row("DII net", crore(snap["dii_latest"]))
    table.add_row("FII 5d", crore(snap["fii_5d"]))
    table.add_row("DII 5d", crore(snap["dii_5d"]))
    table.add_row("score", f"{snap['score']:.0f}" if snap["score"] is not None else "-")
    table.add_row("label", snap["label"])
    pos = query("SELECT pcr, expiry FROM market_positioning ORDER BY as_of DESC LIMIT 1").to_dicts()
    if pos:
        table.add_row("PCR", f"{pos[0]['pcr']:.2f} ({pos[0]['expiry']})")
    console.print(table)

    if snap["insufficient"]:
        console.print(
            f"[dim]Only {snap['days']} session(s) stored. The score stays neutral "
            "until five sessions exist; run `sm daily` to accumulate.[/]"
        )
    else:
        console.print(f"[dim]{snap['days']} sessions of history used.[/]")


def _company_name(symbol: str) -> str | None:
    frame = query(
        "SELECT company FROM index_constituents WHERE upper(symbol) = ? LIMIT 1",
        [symbol.upper()],
    )
    if frame.is_empty():
        return None
    return frame.to_dicts()[0].get("company")


def _universe_symbols(index: str, include_holdings: bool = False) -> list[str]:
    """Constituents of an index, optionally plus the matching holdings."""
    frame = query(
        "SELECT upper(symbol) AS symbol FROM index_constituents WHERE upper(index_name) = ?",
        [index.upper()],
    )
    symbols = {row["symbol"] for row in frame.to_dicts()} if not frame.is_empty() else set()
    if include_holdings:
        table, condition = (
            ("us_positions", "quantity > 0")
            if "S&P" in index.upper()
            else ("lots", "remaining > 1e-9")
        )
        held = query(f"SELECT DISTINCT upper(symbol) AS symbol FROM {table} WHERE {condition}")
        if not held.is_empty():
            symbols |= {row["symbol"] for row in held.to_dicts()}
    return sorted(symbols)


@ingest_app.command("news")
def ingest_news(
    symbol: str = typer.Option(..., "--symbol"),
    days: int = typer.Option(7),
    market: bool = typer.Option(False, help="Also fetch market-wide headlines"),
) -> None:
    """Headlines from Google News RSS, scored deterministically."""
    company = _company_name(symbol)
    with console.status(f"news for {symbol}..."):
        items = news_connector.fetch_symbol(symbol, company, days)
        stored = news_connector.store(items)
    console.print(
        f"[green]news[/] {symbol.upper()} fetched={len(items)} stored={stored} "
        f"company={company or '-'}"
    )
    if market:
        market_items = news_connector.fetch_market(days)
        market_stored = news_connector.store(market_items)
        console.print(f"[green]market news[/] fetched={len(market_items)} stored={market_stored}")


@ingest_app.command("macro-news")
def ingest_macro_news(
    topic: str = typer.Option("all", help="Topic key, or 'all'."),
    days: int = typer.Option(3),
) -> None:
    """Live headlines for Fed/RBI, policy-makers, China, tech, crypto, commodities, climate."""
    if topic == "all":
        topics = sorted(news_connector.MACRO_TOPICS)
    else:
        topics = [topic.lower()]
    fetched = stored = 0
    for name in topics:
        try:
            items = news_connector.fetch_macro(name, days)
            saved = news_connector.store(items)
        except Exception as exc:  # noqa: BLE001
            console.print(f"  [yellow]{name}: {exc}[/]")
            continue
        fetched += len(items)
        stored += saved
        console.print(f"  {name:<12} fetched={len(items)} stored={saved}")
    console.print(f"[green]macro news[/] topics={len(topics)} fetched={fetched} stored={stored}")


@app.command()
def sentiment(symbol: str = typer.Option(..., "--symbol")) -> None:
    """Decayed headline tone and event flags."""
    result = sentiment_engine.summarize(symbol)
    if result["items"] == 0:
        console.print(
            f"[yellow]no news for {symbol.upper()}[/] — run `sm ingest news --symbol {symbol}`"
        )
        return

    table = Table(title=f"sentiment · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("score", f"{result['score']:+.2f}")
    table.add_row("label", result["label"])
    table.add_row("headlines", str(result["items"]))
    table.add_row(
        "events",
        ", ".join(f"{k}×{v}" for k, v in result["events"].items()) or "-",
    )
    console.print(table)

    for item in result["headlines"]:
        tone = item.get("sentiment") or 0.0
        colour = "green" if tone > 0.1 else "red" if tone < -0.1 else "white"
        console.print(f"  [{colour}]{tone:+.2f}[/] {item['title'][:90]}")
    console.print("[dim]Headline tone is noisy and deliberately low-weight.[/]")


@app.command("macro-news")
def macro_news(
    topic: str | None = typer.Option(None, "--topic"),
    days: int = typer.Option(7),
    limit: int = typer.Option(5, help="Headlines shown per topic."),
) -> None:
    """Stored live policy and macro headlines, grouped by topic."""
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    sql = """
        SELECT symbol, published_at, title, source, sentiment
        FROM news_items
        WHERE symbol LIKE 'MACRO:%' AND published_at >= ?
    """
    params: list = [cutoff]
    if topic:
        sql += " AND upper(symbol) = ?"
        params.append(f"MACRO:{topic.upper()}")
    sql += " ORDER BY published_at DESC"
    rows = query(sql, params).to_dicts()
    if not rows:
        console.print("[yellow]no macro news[/] — run `sm ingest macro-news --topic all`")
        return

    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["symbol"].replace("MACRO:", ""), []).append(row)

    summary = Table(title=f"macro news · {days}d", box=None, pad_edge=False)
    summary.add_column("topic")
    summary.add_column("headlines", justify="right")
    summary.add_column("avg tone", justify="right")
    summary.add_column("latest")
    for name in sorted(groups):
        items = groups[name]
        tones = [item["sentiment"] for item in items if item["sentiment"] is not None]
        summary.add_row(
            name,
            str(len(items)),
            f"{sum(tones) / len(tones):+.2f}" if tones else "-",
            str(items[0]["published_at"])[:16],
        )
    console.print(summary)

    for name in sorted(groups):
        console.print(f"[bold]{name}[/]")
        for item in groups[name][:limit]:
            tone = item["sentiment"] or 0.0
            colour = "green" if tone > 0.1 else "red" if tone < -0.1 else "white"
            console.print(
                f"  [{colour}]{tone:+.2f}[/] {str(item['published_at'])[:10]} {item['title'][:100]}"
            )
    console.print("[dim]Headlines are headlines, not verified facts.[/]")


@app.command()
def regime(market: str = typer.Option("IN", help="IN | US")) -> None:
    """Current market regime from trend, breadth, VIX and drawdown."""
    try:
        if market.upper() == "US":
            result = us_regime_engine.run()
            _print_regime(result, "s&p 500")
        else:
            result = regime_engine.run()
            _print_regime(result)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc


@app.command()
def analyze(
    symbol: str = typer.Option(..., "--symbol"),
    market: str = typer.Option("IN", help="IN or US"),
    narrative: bool = typer.Option(False, help="Add grounded LLM narration"),
) -> None:
    """Fundamental + technical view for one instrument. No action label."""
    is_india = market.upper() == "IN"
    fundamental = fundamental_scoring.run([symbol], "INR" if is_india else "USD")
    if not fundamental:
        console.print(f"[yellow]no fundamentals for {symbol}[/]")
        return
    fund = fundamental[0]

    try:
        tech = technical_scoring.run(symbol, market=market)
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/]")
        tech = None

    f_score = fund["composite"]
    t_score = tech["composite"] if tech else None

    if f_score is None or t_score is None:
        alignment = "insufficient data"
    elif f_score >= 70 and t_score >= 60:
        alignment = "aligned strong"
    elif f_score < 45 and t_score < 40:
        alignment = "aligned weak"
    elif f_score >= 65 and t_score < 45:
        alignment = "quality vs weak tape"
    elif f_score < 45 and t_score >= 60:
        alignment = "strong tape vs weak fundamentals"
    else:
        alignment = "mixed"

    table = Table(title=f"{symbol.upper()}", box=None, pad_edge=False)
    table.add_column("engine")
    table.add_column("value", justify="right")
    table.add_row("fundamental", f"{fund['tier']} · {f_score:.0f}" if f_score is not None else "-")
    table.add_row(
        "  profitability",
        f"{fund['profitability']:.0f}" if fund["profitability"] is not None else "-",
    )
    table.add_row("  growth", f"{fund['growth']:.0f}" if fund["growth"] is not None else "-")
    table.add_row(
        "  balance sheet",
        f"{fund['balance_sheet']:.0f}" if fund["balance_sheet"] is not None else "-",
    )
    table.add_row(
        "  cash quality", f"{fund['cash_quality']:.0f}" if fund["cash_quality"] is not None else "-"
    )
    table.add_row(
        "  valuation", f"{fund['valuation']:.0f}" if fund["valuation"] is not None else "-"
    )
    if tech:
        table.add_row("technical", f"{t_score:.0f}" if t_score is not None else "-")
        table.add_row("  trend / momentum", f"{tech['trend']:.0f} / {tech['momentum']:.0f}")
        table.add_row(
            "  relative strength",
            f"{tech['relative_strength']:.0f}" if tech["relative_strength"] is not None else "-",
        )
        table.add_row(
            "  RSI / ATR%",
            f"{tech['rsi']:.1f} / {tech['atr_pct']:.2f}"
            if tech["rsi"] is not None and tech["atr_pct"] is not None
            else "-",
        )
    if is_india:
        smart = alternatives.india_smart_money(symbol)
        if smart["count"]:
            table.add_row(
                "smart money",
                f"{smart['label']} ({smart['score']:.0f})",
            )
        insider_result = insider_engine.summarize(symbol)
        table.add_row(
            "insider",
            f"{insider_result['label']} ({insider_result['score']:.0f})"
            if insider_result["score"] is not None
            else "no disclosures",
        )
        delivery_result = delivery_engine.summarize(symbol)
        table.add_row("delivery", delivery_result["signal"])

    if is_india:
        regime_rows = regime_engine.latest(1).to_dicts()
        if regime_rows:
            row = regime_rows[0]
            table.add_row(
                "regime",
                f"{row['state']} · {row['score']:.0f}"
                if row["score"] is not None
                else str(row["state"]),
            )
        flow = flows_engine.snapshot()
        flow_label = flow["label"] + (f" ({flow['days']}d)" if flow["insufficient"] else "")
        table.add_row("flows", flow_label)

    try:
        macro_result = macro_engine.analyse()
        table.add_row("macro", f"{macro_result['label']} ({macro_result['stress']:.0f})")
    except ValueError:
        table.add_row("macro", "unknown")

    if is_india:
        news = sentiment_engine.summarize(symbol)
        table.add_row(
            "sentiment",
            f"{news['label']} ({news['score']:+.2f}, {news['items']})"
            if news["score"] is not None
            else "no news",
        )
    policy_result = alternatives.policy_summary(symbol)
    if policy_result["count"]:
        table.add_row(
            "policy",
            f"{policy_result['label']} ({policy_result['score']:.0f})",
        )
    govt_result = alternatives.govt_summary(symbol)
    if govt_result["count"]:
        table.add_row(
            "govt awards",
            f"{govt_result['label']} ({govt_result['score']:.0f})",
        )
    theme_result = alternatives.theme_summary(symbol)
    if theme_result["themes"]:
        table.add_row(
            "themes",
            ", ".join(row["theme"] for row in theme_result["themes"][:2]),
        )
    context_rows = []
    try:
        context_rows = alternatives.macro_context(symbol=symbol, days=730, limit=50)
    except Exception:  # noqa: BLE001, S110 - optional context on older warehouses
        pass
    if context_rows:
        latest = context_rows[0]
        table.add_row(
            "macro context",
            f"{len(context_rows)} events · latest {latest['dimension']} ({latest['event_date']})",
        )
    try:
        exposures = [
            row for row in exposure_engine.build(days=1095) if row["symbol"] == symbol.upper()
        ]
    except Exception:  # noqa: BLE001 — derived map is optional
        exposures = []
    if exposures:
        top = exposures[0]
        table.add_row(
            "macro exposure",
            f"{top['theme'].replace('_', ' ')} · {top['evidence'] * 100:.0f} · {top['direction']}",
        )
    if not is_india:
        congress_result = alternatives.congress_summary(symbol)
        if congress_result["buys"] or congress_result["sells"]:
            table.add_row(
                "congress",
                f"{congress_result['label']} ({congress_result['score']:.0f})",
            )
    table.add_row("alignment", alignment)
    console.print(table)

    validation_rows = query(
        """
        SELECT model, horizon, mean_ic, verdict, first_half_ic, second_half_ic
        FROM validation_runs
        WHERE model LIKE 'technical%' OR model LIKE 'fundamental%'
        ORDER BY run_at DESC
        LIMIT 1
        """
    ).to_dicts()
    if validation_rows:
        latest = validation_rows[0]
        if latest["mean_ic"] is not None:
            note = (
                f"Latest validation: {latest['model']} {latest['horizon']}d "
                f"IC {latest['mean_ic']:+.3f} ({latest['verdict']})."
            )
        elif latest.get("mean_spread") is not None:
            note = (
                f"Latest validation: {latest['model']} {latest['horizon']}d "
                f"spread {latest['mean_spread'] * 100:+.2f}% ({latest['verdict']})."
            )
        else:
            note = (
                f"Latest validation: {latest['model']} {latest['horizon']}d ({latest['verdict']})."
            )
        if latest.get("second_half_ic") is not None:
            note += f" Second-half IC {latest['second_half_ic']:+.3f}."
    else:
        note = "Walk-forward validation has not been run."
    suffix = (
        " Positioning history is still accumulating."
        if is_india
        else " India-specific signals are skipped for US names."
    )
    console.print(f"[dim]No action is issued. {note}{suffix}[/]")

    if narrative:
        with console.status("narrating from facts..."):
            try:
                narration = narrator.narrate(symbol, market)
            except Exception as exc:  # noqa: BLE001
                console.print(f"[red]narrator failed: {exc}[/]")
                return
        console.print("\n[bold]narrator[/]")
        console.print(narration.get("text") or narration.get("stderr") or "-")
        console.print(
            f"[dim]model={settings.brain_model} cost=${narration.get('cost', 0):.6f} "
            f"unmatched_numbers={narration.get('grounding_failure', 0):.0%}[/]"
        )
        if narration.get("grounding_failure", 0) > 0.3:
            console.print("[yellow]grounding warning: some numbers were not in the fact pack[/]")


@app.command()
def validate(
    horizon: int = typer.Option(21, help="Forward trading days (21 or 63)"),
    variant: str | None = typer.Option(
        None, help="technical: trend|contrarian; fundamental: quality|value_cash"
    ),
    model: str = typer.Option("technical", help="technical | fundamental"),
) -> None:
    """Walk-forward check: does a score rank forward returns?"""
    if model == "fundamental":
        chosen = variant or "quality"
        try:
            result = fundamental_validation.run(horizon, chosen)
        except ValueError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(code=1) from exc
        title = f"validation · fundamental/{chosen} · {horizon}d"
    else:
        chosen = variant or "trend"
        try:
            result = validation.run(horizon, chosen)
        except ValueError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(code=1) from exc
        title = f"validation · technical/{chosen} · {horizon}d"

    table = Table(title=title, box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")

    def pct(value: float | None) -> str:
        return f"{value * 100:.0f}%" if value is not None else "-"

    table.add_row("symbols", str(result["symbols"]))
    table.add_row("observations", f"{result['observations']:,}")
    table.add_row("rebalance dates", str(result["dates"]))
    table.add_row("mean IC", f"{result['mean_ic']:.4f}" if result["mean_ic"] is not None else "-")
    table.add_row("IC > 0", pct(result["ic_positive"]))
    table.add_row("t-stat", f"{result['t_stat']:.2f}" if result["t_stat"] is not None else "-")
    table.add_row(
        "top minus bottom",
        f"{result['mean_spread'] * 100:+.2f}%" if result["mean_spread"] is not None else "-",
    )
    table.add_row("spread > 0", pct(result["spread_positive"]))
    if result.get("split"):
        first = result["split"]["first_half_ic"]
        second = result["split"]["second_half_ic"]
        table.add_row("first half IC", f"{first:+.4f}" if first is not None else "-")
        table.add_row("second half IC", f"{second:+.4f}" if second is not None else "-")
    table.add_row("verdict", result["verdict"])
    console.print(table)

    if "factors" in result:
        factor_table = Table(title="factor IC", box=None, pad_edge=False)
        factor_table.add_column("factor")
        factor_table.add_column("IC", justify="right")
        factor_table.add_column("t", justify="right")
        factor_table.add_column("IC>0", justify="right")
        factor_table.add_column("spread", justify="right")
        ordered = sorted(
            result["factors"].items(),
            key=lambda item: item[1]["mean_ic"] if item[1]["mean_ic"] is not None else -9,
            reverse=True,
        )
        for factor, stats in ordered:
            factor_table.add_row(
                factor,
                f"{stats['mean_ic']:+.4f}" if stats["mean_ic"] is not None else "-",
                f"{stats['t_stat']:.2f}" if stats["t_stat"] is not None else "-",
                pct(stats["ic_positive"]),
                f"{stats['mean_spread'] * 100:+.2f}%" if stats["mean_spread"] is not None else "-",
            )
        console.print(factor_table)

    console.print(
        "[dim]One sample, one regime. This can show a score is broken; it cannot prove an edge.[/]"
    )


@app.command("validate-exposure")
def validate_exposure(horizon: int = typer.Option(21)) -> None:
    """Event study: do macro stances precede the expected return?"""
    try:
        result = exposure_validation.run(horizon)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"exposure validation · {horizon}d", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")

    def pct(value: float | None) -> str:
        return f"{value * 100:+.2f}%" if value is not None else "-"

    table.add_row("symbols", str(result["symbols"]))
    table.add_row("observations", f"{result['observations']:,}")
    table.add_row("event dates", str(result["dates"]))
    table.add_row(
        "tailwind",
        f"{result['tailwind_n']} · {pct(result['tailwind_mean'])}",
    )
    table.add_row(
        "headwind",
        f"{result['headwind_n']} · {pct(result['headwind_mean'])}",
    )
    table.add_row("spread (tail - head)", pct(result["spread"]))
    table.add_row(
        "directional hit rate",
        f"{result['hit_rate'] * 100:.0f}%" if result["hit_rate"] is not None else "-",
    )
    table.add_row("t-stat", f"{result['t_stat']:.2f}" if result["t_stat"] is not None else "-")
    table.add_row("verdict", result["verdict"])
    console.print(table)

    if result["by_dimension"]:
        by_dim = Table(title="by dimension", box=None, pad_edge=False)
        by_dim.add_column("dimension")
        by_dim.add_column("obs", justify="right")
        by_dim.add_column("tail/head", justify="right")
        by_dim.add_column("spread", justify="right")
        by_dim.add_column("hit", justify="right")
        by_dim.add_column("t", justify="right")
        for name, stats in sorted(
            result["by_dimension"].items(),
            key=lambda item: item[1]["spread"] if item[1]["spread"] is not None else -9,
            reverse=True,
        ):
            by_dim.add_row(
                name,
                str(stats["observations"]),
                f"{stats['tailwind_n']}/{stats['headwind_n']}",
                pct(stats["spread"]),
                f"{stats['hit_rate'] * 100:.0f}%" if stats["hit_rate"] is not None else "-",
                f"{stats['t_stat']:.2f}" if stats["t_stat"] is not None else "-",
            )
        console.print(by_dim)

    console.print(
        "[dim]Overlapping events, one regime. This can show the map is broken; "
        "it cannot prove an edge.[/]"
    )


@app.command()
def daily() -> None:
    """Run the daily ingest: AMFI NAV + latest NSE bhavcopy."""
    init_db().close()
    outcomes: dict[str, str] = {}

    try:
        outcomes["mf_nav"] = f"{amfi.ingest()['rows']:,} schemes"
    except Exception as exc:  # noqa: BLE001
        outcomes["mf_nav"] = f"[red]{exc}[/]"

    try:
        flow = flows_connector.ingest()
        outcomes["flows"] = f"{flow['rows']} rows on {flow['date']}"
    except Exception as exc:  # noqa: BLE001
        outcomes["flows"] = f"[yellow]{exc}[/]"

    try:
        macro_result = macro_connector.ingest()
        outcomes["macro"] = f"{macro_result['rows']} rows"
    except Exception as exc:  # noqa: BLE001
        outcomes["macro"] = f"[yellow]{exc}[/]"

    try:
        fetched = stored = 0
        for name in sorted(news_connector.MACRO_TOPICS):
            items = news_connector.fetch_macro(name, days=1)
            fetched += len(items)
            stored += news_connector.store(items)
        outcomes["macro_news"] = f"{stored} headlines"
    except Exception as exc:  # noqa: BLE001
        outcomes["macro_news"] = f"[yellow]{exc}[/]"

    day = dt.date.today()
    for _ in range(8):
        if day.weekday() < 5:
            try:
                result = nse.ingest(day)
                outcomes["bhavcopy"] = f"{result['rows']:,} rows on {result['date']}"
                break
            except Exception as exc:  # noqa: BLE001
                outcomes["bhavcopy"] = f"[yellow]{day}: {exc}[/]"
        day -= dt.timedelta(days=1)

    for key, value in outcomes.items():
        console.print(f"{key:<9}: {value}")
    status()


@app.command()
def portfolio(account: str | None = typer.Option(None, help="Filter by account")) -> None:
    """Positions with unrealised P&L and long/short-term split."""
    frame = portfolio_report.positions(account)
    if frame.is_empty():
        console.print("[yellow]no positions[/] — import a tradebook first")
        return
    table = Table(title="portfolio", show_lines=False, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("qty", "right"),
        ("avg", "right"),
        ("ltp", "right"),
        ("value", "right"),
        ("P&L", "right"),
        ("P&L%", "right"),
        ("LT/ST", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    for row in frame.iter_rows(named=True):
        pnl = row["pnl"] or 0
        pct = row["pnl_pct"] or 0
        colour = "green" if pnl >= 0 else "red"
        table.add_row(
            row["symbol"] or row["isin"],
            f"{row['qty']:.0f}",
            f"{row['avg_cost']:.2f}",
            f"{row['ltp']:.2f}" if row["ltp"] is not None else "-",
            f"{row['value']:,.0f}",
            f"[{colour}]{pnl:,.0f}[/]",
            f"[{colour}]{pct:+.1f}%[/]",
            f"{row['long_term_qty']:.0f}L/{row['short_term_qty']:.0f}S",
        )
    console.print(table)
    invested = float(frame["invested"].sum())
    value = float(frame["value"].sum())
    pnl = value - invested
    console.print(
        f"[dim]equity sleeve: invested ₹{invested:,.0f} · value ₹{value:,.0f} · "
        f"P&L ₹{pnl:,.0f} ({(pnl / invested * 100) if invested else 0:+.1f}%)[/]"
    )


@app.command("xirr")
def xirr_report(account: str | None = typer.Option(None, help="Filter by account")) -> None:
    """Money-weighted annual return of the current book."""
    con = init_db()
    try:
        flows = cashflows_from_db(con, account)
    finally:
        con.close()
    if len(flows) < 2:
        console.print("[yellow]not enough cashflows[/] — import a tradebook first")
        return
    rate = compute_xirr(flows)
    if rate is None:
        console.print("[red]no real root[/] — cashflows do not change sign")
        return
    console.print(
        f"XIRR [bold]{rate * 100:.2f}%[/] over {len(flows)} cashflows "
        f"({flows[0][0]} to {flows[-1][0]})"
    )


@app.command("sleeve-risk")
def sleeve_risk(single_cap: float = typer.Option(0.60)) -> None:
    """Risk allocation across Indian equity, funds, and US."""
    try:
        result = cross_sleeve.build(single_cap)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    table = Table(title="cross-sleeve · erc", box=None, pad_edge=False)
    for column, justify in (
        ("sleeve", "left"),
        ("vol", "right"),
        ("cur%", "right"),
        ("tgt%", "right"),
        ("value", "right"),
        ("Δ", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for row in result["sleeves"]:
        colour = "green" if row["delta"] >= 0 else "red"
        table.add_row(
            row["sleeve"],
            f"{row['vol'] * 100:.0f}",
            f"{row['current'] * 100:.1f}",
            f"{row['target'] * 100:.1f}",
            f"{row['value']:,.0f}",
            f"[{colour}]{row['delta'] * 100:+.1f}[/]",
        )
    console.print(table)

    metrics = result["metrics"]
    console.print(
        f"total ₹{result['total']:,.0f} · vol {metrics['vol'] * 100:.1f}% · "
        f"max drawdown {metrics['max_drawdown'] * 100:.1f}% · "
        f"effective N {metrics['effective_n']:.1f} · {result['days']} days"
    )

    for row in result["sleeves"]:
        if abs(row["delta"]) < 0.02:
            continue
        action = "ADD " if row["delta"] > 0 else "TRIM"
        colour = "green" if row["delta"] > 0 else "red"
        amount = abs(row["delta"]) * result["total"]
        console.print(f"[{colour}]{action}[/] {row['sleeve']} ₹{amount:,.0f}")

    console.print(
        "[dim]Sleeve risk only. The equity/fund/US split is a risk choice, "
        "not a return forecast.[/]"
    )


@app.command()
def networth() -> None:
    """Combined view: Indian equity, mutual funds, US holdings."""
    equity = allocation_engine.holdings_total() or 0.0
    equity_invested = allocation_engine.holdings_invested() or 0.0

    fund_rows = mf.valuation()
    funds = sum(row["value"] for row in fund_rows)
    funds_invested = sum(row["invested"] for row in fund_rows)

    usdinr = None
    try:
        macro = macro_engine.analyse()
        usdinr = macro["series"].get("USDINR", {}).get("value")
    except ValueError:
        pass
    us_rows = indmoney.summary(usdinr=usdinr)
    us_inr = sum(row["value_inr"] or 0 for row in us_rows)
    us_invested = sum((row["invested"] or 0) * (usdinr or 0) for row in us_rows)

    cash_value = cash_engine.total()
    total = equity + funds + us_inr + cash_value
    total_invested = equity_invested + funds_invested + us_invested + cash_value
    if total <= 0:
        console.print("[yellow]no portfolio imported[/]")
        return

    table = Table(title="net worth", box=None, pad_edge=False)
    for column, justify in (
        ("sleeve", "left"),
        ("invested", "right"),
        ("value", "right"),
        ("P&L", "right"),
        ("P&L%", "right"),
        ("share", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    for name, invested, value in (
        ("Indian equity", equity_invested, equity),
        ("Mutual funds", funds_invested, funds),
        ("US holdings", us_invested, us_inr),
        ("Cash", cash_value, cash_value),
    ):
        pnl = value - invested
        pct = (pnl / invested * 100.0) if invested else 0.0
        colour = "green" if pnl >= 0 else "red"
        table.add_row(
            name,
            f"{invested:,.0f}" if invested else "-",
            f"{value:,.0f}",
            f"[{colour}]{pnl:,.0f}[/]" if invested else "-",
            f"[{colour}]{pct:+.1f}%[/]" if invested else "-",
            f"{value / total * 100:.1f}%",
        )
    pnl = total - total_invested
    colour = "green" if pnl >= 0 else "red"
    table.add_row(
        "[bold]total[/]",
        f"[bold]{total_invested:,.0f}[/]" if total_invested else "-",
        f"[bold]{total:,.0f}[/]",
        f"[{colour}][bold]{pnl:,.0f}[/][/]" if total_invested else "-",
        f"[{colour}]{pnl / total_invested * 100:+.1f}%[/]" if total_invested else "-",
        "100.0%",
    )
    console.print(table)
    if usdinr:
        console.print(f"[dim]USD/INR {usdinr:.2f} · US sleeve converted at spot[/]")


@app.command()
def risk(
    index: str = typer.Option("NIFTY 50"),
    capital: float | None = typer.Option(
        None, help="Equity sleeve value in INR; defaults to current holdings"
    ),
    single_cap: float = typer.Option(0.08),
    sector_cap: float = typer.Option(0.25),
    cash_floor: float = typer.Option(0.05),
    top: int = typer.Option(20),
    symbols: str | None = typer.Option(None, help="Comma-separated subset"),
    method: str = typer.Option("erc", help="erc | inverse_vol"),
    universe: str = typer.Option(
        "index", help="index (Nifty 50 model) | current (your holdings only)"
    ),
) -> None:
    """Risk-based allocation with caps and regime deployment."""
    constraints = allocation_engine.Constraints(
        single_cap=single_cap, sector_cap=sector_cap, cash_floor=cash_floor
    )
    wanted = [s.strip() for s in symbols.split(",")] if symbols else None
    try:
        result = allocation_engine.build(
            index,
            constraints,
            symbols=wanted,
            method=method,
            universe_mode=universe,
        )
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    if capital is None:
        capital = allocation_engine.holdings_total() or 1_000_000.0

    console.print(
        f"[bold]{result['index']}[/] · {result['method']} · "
        f"regime {result['regime']} · "
        f"deploy {result['deploy'] * 100:.0f}% · cash {result['cash'] * 100:.0f}% · "
        f"sleeve ₹{capital:,.0f}"
    )
    try:
        macro_result = macro_engine.analyse()
        console.print(
            f"macro stress {macro_result['stress']:.0f} "
            f"({macro_result['label']}) · policy unchanged"
        )
    except ValueError:
        pass

    table = Table(box=None, pad_edge=False)
    for column, justify in (
        ("sym", "left"),
        ("sector", "left"),
        ("vol%", "right"),
        ("tgt%", "right"),
        ("value", "right"),
        ("cur%", "right"),
        ("delta", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)

    current = result["current"]
    weights = result["weights"]
    for symbol, weight in sorted(weights.items(), key=lambda kv: kv[1], reverse=True)[:top]:
        sector = (result["sectors"].get(symbol) or "-")[:16]
        cur = current.get(symbol, 0.0) if current else None
        delta = (weight - cur) if cur is not None else None
        table.add_row(
            symbol,
            sector,
            f"{result['vols'].get(symbol, 0) * 100:.0f}",
            f"{weight * 100:.1f}",
            f"{weight * capital:,.0f}",
            f"{cur * 100:.1f}" if cur is not None else "-",
            f"{delta * 100:+.1f}" if delta is not None else "-",
        )
    console.print(table)

    metrics = result["metrics"]
    console.print(
        f"portfolio vol {metrics['vol'] * 100:.1f}% · "
        f"max drawdown {metrics['max_drawdown'] * 100:.1f}% · "
        f"effective N {metrics['effective_n']:.1f} · "
        f"top-5 {metrics['top5'] * 100:.0f}%"
    )

    if not current:
        console.print("[dim]No holdings imported; showing target weights only.[/]")
    else:
        today = dt.date.today()
        fy_start = dt.date(today.year if today.month >= 4 else today.year - 1, 4, 1)
        realized = query(
            """
            SELECT coalesce(sum(pnl), 0) AS gain FROM realized
            WHERE term = 'LONG' AND pnl > 0 AND sell_date >= ?
            """,
            [fy_start],
        )
        ltcg_used = float(realized.row(0)[0] or 0.0)

        skip = set(result.get("excluded", []))
        for symbol in sorted((set(weights) | set(current)) - skip):
            weight = weights.get(symbol, 0.0)
            cur = current.get(symbol, 0.0)
            delta = weight - cur
            if abs(delta) < 0.01:
                continue
            value = delta * capital
            action = "BUY " if delta > 0 else "SELL"
            colour = "green" if delta > 0 else "red"
            console.print(
                f"[{colour}]{action}[/] {symbol} {abs(value):,.0f} ({delta * 100:+.1f} pts)"
            )
            if delta < 0:
                plan = allocation_engine.trim_plan(
                    symbol,
                    -value,
                    result["prices"].get(symbol, 0.0),
                    ltcg_used=ltcg_used,
                )
                if plan:
                    for lot in plan[:3]:
                        console.print(
                            f"    lot {lot['lot_id']} · {lot['quantity']:.0f} sh · "
                            f"{lot['term']} · est tax {lot['est_tax']:,.0f}"
                        )
                    ltcg_used += sum(lot["exemption_used"] for lot in plan)
                else:
                    console.print("    [dim]no lots — import a tradebook for tax-aware trims[/]")

    if result.get("excluded"):
        console.print(
            "[yellow]excluded (missing or bad price history)[/] " + ", ".join(result["excluded"])
        )
    universe_note = (
        "Universe = your current holdings (rebalance)."
        if result.get("universe_mode") == "current"
        else f"Universe = {result['index']}; holdings outside it get a 0% target."
    )
    console.print(
        "[dim]Risk allocation only. No alpha is assumed; scores are unvalidated. "
        f"{universe_note}[/]"
    )


@app.command()
def think(
    prompt: str = typer.Argument(..., help="Question or task for the brain."),
    model: str | None = typer.Option(None, help="provider/model; default is a free model"),
    session: str | None = typer.Option(None, help="Reuse a session for prompt caching"),
) -> None:
    """Ask the OpenCode brain. Facts only; no market data is fetched."""
    result = brain.run(prompt, model=model, session=session, task="cli")
    console.print(result["text"] or result["stderr"] or "[red]no output[/]")
    console.print(
        f"[dim]model={model or settings.brain_model} "
        f"cost=${result['cost']:.6f} "
        f"tokens={result['tokens']['input']}->{result['tokens']['output']} "
        f"{result['latency_s']}s session={result['session_id']}[/]"
    )


@app.command()
def refresh(
    period: str = typer.Option("2y"),
    news: bool = typer.Option(True),
    insider: bool = typer.Option(True),
) -> None:
    """Refresh prices, regime, news and technicals for held positions."""
    held = sorted((allocation_engine.holdings() or {}).keys())
    us_symbols = sorted({row["symbol"].upper() for row in indmoney.summary()})

    if held:
        batch = yahoo.ingest_many(held + ["^NSEI", "^INDIAVIX"], period=period)
        console.print(f"[green]prices[/] India loaded {batch['loaded']}/{batch['requested']}")
    if us_symbols:
        batch = yahoo.ingest_many(us_symbols + ["^GSPC"], period=period, market="US")
        console.print(f"[green]prices[/] US loaded {batch['loaded']}/{batch['requested']}")

    try:
        result = regime_engine.run()
        console.print(f"[green]regime[/] {result['state']} · {result['score']:.0f}")
    except Exception as exc:  # noqa: BLE001
        console.print(f"[yellow]regime[/] {exc}")

    if news:
        fetched = 0
        for symbol in held:
            try:
                items = news_connector.fetch_symbol(symbol, _company_name(symbol), 7)
                fetched += news_connector.store(items)
            except Exception:  # noqa: BLE001, S112
                continue
        console.print(f"[green]news[/] stored {fetched}")

    if insider:
        for symbol in held:
            try:
                insider_connector.ingest(symbol)
            except Exception:  # noqa: BLE001, S112
                continue
        console.print(f"[green]insider[/] refreshed {len(held)} symbols")

    technicals = 0
    for symbol in held:
        try:
            technical_scoring.run(symbol)
            technicals += 1
        except Exception:  # noqa: BLE001, S112
            continue
    for symbol in us_symbols:
        try:
            technical_scoring.run(symbol, market="US")
            technicals += 1
        except Exception:  # noqa: BLE001, S112
            continue
    console.print(f"[green]technicals[/] {technicals} symbols")


@ingest_app.command("congress")
def ingest_congress(
    ticker: str = typer.Option(..., "--ticker"),
    limit: int = typer.Option(100),
) -> None:
    """US congressional STOCK Act trades for one ticker."""
    try:
        result = congress_connector.ingest(ticker, limit)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]congress_trades[/] {result['ticker']} rows={result['rows']}")


@ingest_app.command("usaspending")
def ingest_usaspending(
    symbol: str = typer.Option(..., "--symbol"),
    name: str = typer.Option(..., "--name", help="Recipient search name"),
    years: int = typer.Option(3),
) -> None:
    """US federal contracts and grants for one company."""
    try:
        result = usaspending_connector.ingest(symbol, name, years)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]govt_awards[/] {result['symbol']} rows={result['rows']}")


@import_app.command("research")
def import_research(
    path: str = typer.Argument(..., help="CSV with a 'kind' column"),
    replace: bool = typer.Option(False, help="Replace existing rows of the same kind"),
) -> None:
    """Import policy, theme, and startup research rows."""
    try:
        result = research.import_file(path, replace)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]research[/] policy={result['policy']} "
        f"themes={result['themes']} startups={result['startups']} "
        f"smart_money={result['smart_money']} macro={result['macro']}"
    )


@app.command()
def policy(symbol: str = typer.Option(..., "--symbol")) -> None:
    """Government incentives, PLI approvals and orders."""
    result = alternatives.policy_summary(symbol)
    table = Table(title=f"policy · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
    table.add_row("label", result["label"])
    table.add_row("events", str(result["count"]))
    table.add_row("total", f"{result['total']:,.0f}")
    console.print(table)
    for event in result["events"][:6]:
        console.print(
            f"  {event['event_date']} {event['scheme'][:28]:<28} "
            f"{event['event_type']:<10} {event.get('currency') or ''} "
            f"{event['amount'] or 0:,.0f}"
        )


@app.command()
def govt(symbol: str = typer.Option(..., "--symbol")) -> None:
    """US federal contracts and grants."""
    result = alternatives.govt_summary(symbol)
    table = Table(title=f"government awards · {symbol.upper()}", box=None, pad_edge=False)
    table.add_column("metric")
    table.add_column("value", justify="right")
    table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
    table.add_row("label", result["label"])
    table.add_row("awards", str(result["count"]))
    table.add_row("total ($)", f"{result['total']:,.0f}")
    console.print(table)
    for award in result["awards"][:6]:
        console.print(
            f"  {award['agency'][:28]:<28} ${award['amount'] or 0:,.0f} "
            f"{(award['start_date'] or '')}"
        )


@app.command("smart-money")
def smart_money(
    symbol: str = typer.Option(..., "--symbol"),
    market: str = typer.Option("IN"),
) -> None:
    """Congressional trades (US) or insider/promoter activity (India)."""
    if market.upper() == "US":
        result = alternatives.congress_summary(symbol)
        table = Table(title=f"congress · {symbol.upper()}", box=None, pad_edge=False)
        table.add_column("metric")
        table.add_column("value", justify="right")
        table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
        table.add_row("label", result["label"])
        table.add_row("buys / sells", f"{result['buys']} / {result['sells']}")
        table.add_row("members", str(result["members"]))
        table.add_row("net ($)", f"{result['net']:,.0f}")
        console.print(table)
        for trade in result["trades"][:6]:
            console.print(
                f"  {trade['transaction_date']} {trade['member'][:26]:<26} "
                f"{trade['side']:<4} {(trade['amount_high'] or 0):,.0f}"
            )
    else:
        result = insider_engine.summarize(symbol)
        table = Table(title=f"insider · {symbol.upper()}", box=None, pad_edge=False)
        table.add_column("metric")
        table.add_column("value", justify="right")
        table.add_row("score", f"{result['score']:.0f}" if result["score"] is not None else "-")
        table.add_row("label", result["label"])
        table.add_row("buys / sells", f"{result['buys']} / {result['sells']}")
        table.add_row("promoter buys", str(result["promoter_buys"]))
        table.add_row("cluster", "yes" if result["cluster"] else "no")
        console.print(table)

        imported = alternatives.india_smart_money(symbol)
        if imported["count"]:
            console.print(
                f"[bold]disclosed deals[/] {imported['label']} "
                f"({imported['score']:.0f}) · {imported['count']} events"
            )
            for event in imported["events"][:6]:
                console.print(
                    f"  {event['event_date']} {event['holder'][:26]:<26} "
                    f"{event['event_type']:<12} {event.get('currency') or ''} "
                    f"{event['amount'] or 0:,.0f}"
                )


@app.command()
def themes(symbol: str | None = typer.Option(None, "--symbol")) -> None:
    """Theme exposure map."""
    if symbol:
        result = alternatives.theme_summary(symbol)
        if not result["themes"]:
            console.print(f"[yellow]no theme mapping for {symbol.upper()}[/]")
            return
        table = Table(title=f"themes · {symbol.upper()}", box=None, pad_edge=False)
        table.add_column("theme")
        table.add_column("exposure", justify="right")
        table.add_column("rationale")
        for row in result["themes"]:
            table.add_row(
                row["theme"], f"{row['exposure'] * 100:.0f}%", (row["rationale"] or "")[:40]
            )
        console.print(table)
    else:
        rows = alternatives.theme_universe()
        table = Table(title="theme universe", box=None, pad_edge=False)
        table.add_column("theme")
        table.add_column("companies", justify="right")
        table.add_column("avg exposure", justify="right")
        for row in rows:
            table.add_row(row["theme"], str(row["companies"]), f"{row['avg_exposure'] * 100:.0f}%")
        console.print(table)


@app.command()
def startups(
    sector: str | None = typer.Option(None, "--sector"),
    symbol: str | None = typer.Option(None, "--symbol", help="Read through this stock's themes"),
) -> None:
    """Imported startup funding rounds, for theme read-through."""
    if symbol:
        theme_rows = alternatives.theme_summary(symbol)["themes"]
        if not theme_rows:
            console.print(f"[yellow]no theme mapping for {symbol.upper()}[/]")
            return
        mapping = {
            "defence": "defence",
            "battery": "ev",
            "ev": "ev",
            "railways": "climate",
            "power": "climate",
            "solar": "climate",
            "data centres": "data infrastructure",
            "ai": "ai",
            "space": "space",
            "semiconductors": "semiconductors",
            "fintech": "fintech",
            "health": "health",
            "robotics": "robotics",
            "water": "climate",
        }
        keywords = {
            mapping[theme.lower()]
            for theme in (row["theme"] for row in theme_rows)
            if theme.lower() in mapping
        }
        rows = [
            row
            for row in alternatives.startup_deals(None, 250)
            if (row["sector"] or "").lower() in keywords
        ]
        console.print(
            f"[dim]read-through from {symbol.upper()} themes: {', '.join(sorted(keywords))}[/]"
        )
    else:
        rows = alternatives.startup_deals(sector)
    if not rows:
        console.print("[yellow]no startup deals imported[/] — run `sm import research FILE`")
        return
    table = Table(title="startup deals", box=None, pad_edge=False)
    for column in ("date", "company", "sector", "round", "amount", "investors"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            str(row["deal_date"] or ""),
            (row["company"] or "")[:24],
            (row["sector"] or "")[:16],
            (row["round"] or "")[:12],
            f"{row.get('currency') or ''} {row['amount'] or 0:,.0f}",
            (row["investors"] or "")[:24],
        )
    console.print(table)


@app.command()
def exposures(
    symbol: str | None = typer.Option(None, "--symbol"),
    theme: str | None = typer.Option(None, "--theme", help="Substring theme filter."),
    dimension: str | None = typer.Option(None, "--dimension"),
    days: int = typer.Option(1095),
    min_evidence: float = typer.Option(0.0, help="Minimum evidence score, 0 to 1."),
    limit: int = typer.Option(40),
    notes: bool = typer.Option(False, "--notes", help="Show the latest linked note."),
) -> None:
    """Symbol-to-theme map derived from imported macro context."""
    try:
        init_db().close()
        rows = exposure_engine.build(days=days)
    except Exception as exc:
        console.print(f"[red]{exc}[/] — run `sm init` first")
        raise typer.Exit(code=1) from exc
    if symbol:
        rows = [row for row in rows if row["symbol"] == symbol.upper()]
    if theme:
        wanted = theme.lower().replace(" ", "_")
        rows = [row for row in rows if wanted in row["theme"].lower().replace(" ", "_")]
    if dimension:
        wanted = dimension.lower()
        rows = [row for row in rows if wanted in row["dimensions"].split(",")]
    rows = [row for row in rows if row["evidence"] >= min_evidence][:limit]
    if not rows:
        console.print(
            "[yellow]no derived exposures[/] — import macro context first "
            "(see docs/MACRO_RESEARCH_PROMPT.md)"
        )
        return

    table = Table(title="macro exposure map", box=None, pad_edge=False)
    table.add_column("symbol", no_wrap=True)
    table.add_column("theme")
    table.add_column("events", justify="right", no_wrap=True)
    table.add_column("evidence", justify="right", no_wrap=True)
    table.add_column("tilt", justify="right", no_wrap=True)
    table.add_column("signal", no_wrap=True)
    table.add_column("latest", no_wrap=True)
    if notes:
        table.add_column("note")

    for row in rows:
        cells = [
            row["symbol"],
            row["theme"].replace("_", " "),
            str(row["events"]),
            f"{row['evidence'] * 100:.0f}",
            f"{row['tilt']:+.2f}",
            row["direction"],
            str(row["latest"]),
        ]
        if notes:
            note = " ".join(str(row["note"] or "").split())
            cells.append(note[:70] + ("…" if len(note) > 70 else ""))
        table.add_row(*cells)
    console.print(table)
    console.print(
        "[dim]Evidence strength from dated research rows, not revenue exposure. "
        "Excluded from allocation weights.[/]"
    )


@app.command("macro-context")
def macro_context(
    dimension: str | None = typer.Option(None, "--dimension"),
    country: str | None = typer.Option(None, "--country"),
    symbol: str | None = typer.Option(None, "--symbol"),
    days: int = typer.Option(365),
    limit: int = typer.Option(60),
) -> None:
    """Imported rates, bonds, flows, China, policy, tech, crypto, commodity and climate context."""
    init_db().close()
    if not (dimension or country or symbol):
        summary = alternatives.macro_context_summary(days)
        if not summary:
            console.print(
                "[yellow]no macro context imported[/] — run "
                "`sm import research FILE` (see docs/MACRO_RESEARCH_PROMPT.md)"
            )
            return
        table = Table(title=f"macro context · {days}d", box=None, pad_edge=False)
        table.add_column("dimension")
        table.add_column("events", justify="right")
        table.add_column("latest")
        table.add_column("countries", justify="right")
        for row in summary:
            table.add_row(
                row["dimension"],
                str(row["events"]),
                str(row["latest"]),
                str(row["countries"]),
            )
        console.print(table)
        return

    rows = alternatives.macro_context(
        dimension=dimension,
        country=country,
        symbol=symbol,
        days=days,
        limit=limit,
    )
    if not rows:
        console.print("[yellow]no matching macro context[/]")
        return

    title = " · ".join(
        part for part in (dimension, country, symbol and symbol.upper(), f"{days}d") if part
    )
    table = Table(title=f"macro context · {title}", box=None, pad_edge=False)
    table.add_column("date")
    table.add_column("dim")
    table.add_column("country")
    table.add_column("series")
    table.add_column("value", justify="right")
    table.add_column("stance")
    table.add_column("note")

    for row in rows:
        value = alternatives.format_value(row["value"], row["unit"])
        table.add_row(
            str(row["event_date"] or ""),
            row["dimension"] or "",
            row["country"] or "",
            row["series"] or "",
            value,
            row["stance"] or "",
            row["note"] or "",
        )
    console.print(table)
    console.print("[dim]Imported context, not a signal. Excluded from allocation weights.[/]")


@import_app.command("fund-holdings")
def import_fund_holdings(path: str = typer.Argument(..., help="scheme, stock, weight CSV")) -> None:
    """Stock-level fund holdings, for overlap analysis."""
    try:
        result = fund_holdings.import_file(path)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]fund_holdings[/] rows={result['rows']} skipped={result['skipped']}")


@import_app.command("events")
def import_events(
    path: str = typer.Argument(
        ..., help="CSV: event_date,category,event_type,title,symbol,market,detail,source_url"
    ),
) -> None:
    """Import a dated event list (geopolitics, elections, budget dates)."""
    try:
        result = events_importer.import_file(path)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]events[/] {result['file']} added={result['added']} skipped={result['skipped']}"
    )


@import_app.command("startup-list")
def import_startup_list(
    path: str | None = typer.Option(
        None, help="CSV: symbol,company,sector,note (defaults to the seed file)"
    ),
) -> None:
    """Curated list of listed new-age companies, for the high-risk sleeve."""
    try:
        result = startup_list.import_file(path or startup_list.DEFAULT)
    except Exception as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]listed_startups[/] {result['rows']} names from {result['file']}")
    console.print("[dim]Membership is a manual taxonomy, not an official classification.[/]")


@app.command("mf-score")
def mf_score(top: int = typer.Option(40, help="Rows to display")) -> None:
    """Fund quality: returns, risk, downside capture."""
    try:
        rows = fund_score.run()
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    if not rows:
        console.print("[yellow]no usable NAV history[/]")
        return

    table = Table(title=f"fund quality · scored {len(rows)} schemes", box=None, pad_edge=False)
    for column, justify in (
        ("fund", "left"),
        ("1y", "right"),
        ("3y", "right"),
        ("vol", "right"),
        ("maxDD", "right"),
        ("sharpe", "right"),
        ("score", "right"),
    ):
        table.add_column(column, justify=justify, no_wrap=True)
    for row in rows[:top]:
        table.add_row(
            row["scheme_name"][:32],
            f"{row['cagr_1y'] * 100:+.0f}%" if row["cagr_1y"] is not None else "-",
            f"{row['cagr_3y'] * 100:+.0f}%" if row["cagr_3y"] is not None else "-",
            f"{row['vol'] * 100:.0f}%",
            f"{row['max_dd'] * 100:.0f}%",
            f"{row['sharpe']:.2f}" if row["sharpe"] is not None else "-",
            f"{row['score']:.0f}",
        )
    console.print(table)
    console.print(
        "[dim]Quality score uses 3y return, Sharpe, max drawdown and downside capture. "
        "Not a forecast.[/]"
    )


@app.command()
def overlap() -> None:
    """Pairwise overlap between funds."""
    result = overlap_engine.build()
    if not result["pairs"]:
        console.print("[yellow]no fund holdings imported[/] — run `sm import fund-holdings FILE`")
        return
    table = Table(title="fund overlap", box=None, pad_edge=False)
    table.add_column("fund A")
    table.add_column("fund B")
    table.add_column("overlap", justify="right")
    for pair in result["pairs"][:15]:
        table.add_row(
            pair["left_name"][:28],
            pair["right_name"][:28],
            f"{pair['overlap'] * 100:.0f}%",
        )
    console.print(table)
    console.print(
        f"[dim]{result['funds']} funds · {result['stocks']} distinct stocks · "
        f"effective distinct stocks {result['effective_stocks']:.1f}[/]"
    )


@app.command("regime-history")
def regime_history(days: int = typer.Option(30)) -> None:
    """Recompute and show the daily regime series."""
    try:
        count = regime_engine.backfill()
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]regime history[/] {count} days")
    rows = regime_engine.latest(days).to_dicts()
    table = Table(title=f"last {days} days", box=None, pad_edge=False)
    table.add_column("date")
    table.add_column("state")
    table.add_column("score", justify="right")
    table.add_column("breadth", justify="right")
    for row in rows:
        table.add_row(
            str(row["trade_date"]),
            str(row["state"]),
            f"{row['score']:.0f}" if row["score"] is not None else "-",
            f"{row['breadth']:.0f}%" if row["breadth"] is not None else "-",
        )
    console.print(table)


@app.command()
def digest() -> None:
    """Write a local Markdown digest. No email."""
    from pathlib import Path

    today = dt.date.today()
    equity = allocation_engine.holdings_total() or 0.0
    funds = sum(row["value"] for row in mf.valuation())
    usdinr = None
    try:
        usdinr = macro_engine.analyse()["series"]["USDINR"]["value"]
    except ValueError:
        pass
    us_rows = indmoney.summary(usdinr=usdinr)
    us_value = sum(row["value_inr"] or 0 for row in us_rows)
    cash = cash_engine.total()
    total = equity + funds + us_value + cash

    lines = [f"# Portfolio digest — {today}", ""]
    lines += [
        "## Net worth",
        f"- Indian equity: ₹{equity:,.0f}",
        f"- Mutual funds: ₹{funds:,.0f}",
        f"- US: ₹{us_value:,.0f}",
        f"- Cash: ₹{cash:,.0f}",
        f"- **Total: ₹{total:,.0f}**",
        "",
    ]

    for market, label in (("IN", "India"), ("US", "US")):
        try:
            row = (
                regime_engine.latest(1).to_dicts()[0] if market == "IN" else us_regime_engine.run()
            )
            lines.append(f"## {label} regime")
            lines.append(f"- {row['state']} · score {row['score']:.0f}")
            lines.append("")
        except Exception:  # noqa: BLE001, S112
            continue

    try:
        macro = macro_engine.analyse()
        lines += [
            "## Macro",
            f"- stress {macro['stress']:.0f} ({macro['label']})",
            "",
        ]
    except ValueError:
        pass

    flows = flows_engine.snapshot()
    lines += ["## FII / DII", f"- {flows['label']} ({flows['days']} sessions)", ""]

    upcoming = sorted(
        events_engine.upcoming(14),
        key=lambda row: (events_engine.priority(row), row["event_date"]),
    )
    if upcoming:
        lines.append("## Upcoming events")
        for row in upcoming[:8]:
            lines.append(
                f"- {row['event_date']}: {row.get('category') or ''} · "
                f"{row.get('symbol') or 'market'} · {(row.get('title') or '')[:70]}"
            )
        lines.append("")

    # The scores table keeps one row per (isin, as_of, model): every run adds a
    # date and a symbol can appear under both the percentile and absolute
    # model. Take only the latest run and keep one row per symbol.
    scores = query(
        """
        SELECT symbol,
               CASE WHEN isin LIKE 'CIK:%' THEN 'US' ELSE 'IN' END AS market,
               composite, tier
        FROM scores
        WHERE as_of = (SELECT max(as_of) FROM scores)
        QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY composite DESC) = 1
        ORDER BY composite DESC
        LIMIT 5
        """
    ).to_dicts()
    if scores:
        lines.append("## Top scores")
        for row in scores:
            lines.append(
                f"- {row['symbol']} ({row['market']}): {row['tier']} · {row['composite']:.0f}"
            )
        lines.append("")

    policy = query(
        "SELECT symbol, count(*) AS events FROM policy_events GROUP BY symbol ORDER BY events DESC LIMIT 5"
    ).to_dicts()
    if policy:
        lines.append("## Policy activity")
        for row in policy:
            lines.append(f"- {row['symbol']}: {row['events']} events")
        lines.append("")

    overlap_result = overlap_engine.build()
    if overlap_result["pairs"]:
        top = overlap_result["pairs"][0]
        lines += [
            "## Fund overlap",
            (f"- highest: {top['left_name']} / {top['right_name']} {top['overlap'] * 100:.0f}%"),
            f"- effective distinct stocks: {overlap_result['effective_stocks']:.1f}",
            "",
        ]

    themes = alternatives.theme_universe()[:5]
    if themes:
        lines.append("## Themes")
        for row in themes:
            lines.append(
                f"- {row['theme']}: {row['companies']} companies, "
                f"avg exposure {row['avg_exposure'] * 100:.0f}%"
            )
        lines.append("")

    path = Path("reports") / f"digest_{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    console.print(f"[green]digest[/] {path}")


@watch_app.command("add")
def watch_add(
    symbol: str = typer.Argument(...),
    market: str = typer.Option("IN"),
    note: str = typer.Option(""),
) -> None:
    con = init_db()
    try:
        con.execute(
            "INSERT OR REPLACE INTO watchlist (symbol, market, note, added_on) VALUES (?,?,?,?)",
            [symbol.upper(), market.upper(), note, dt.date.today()],
        )
    finally:
        con.close()
    console.print(f"[green]watch[/] {symbol.upper()} ({market.upper()})")


@watch_app.command("remove")
def watch_remove(symbol: str = typer.Argument(...), market: str = typer.Option("IN")) -> None:
    con = init_db()
    try:
        con.execute(
            "DELETE FROM watchlist WHERE upper(symbol) = ? AND upper(market) = ?",
            [symbol.upper(), market.upper()],
        )
    finally:
        con.close()
    console.print(f"[green]removed[/] {symbol.upper()}")


@watch_app.command("list")
def watch_list() -> None:
    rows = query(
        "SELECT symbol, market, note, added_on FROM watchlist ORDER BY added_on DESC"
    ).to_dicts()
    if not rows:
        console.print("[yellow]watchlist empty[/]")
        return
    table = Table(title="watchlist", box=None, pad_edge=False)
    for column in ("symbol", "market", "note", "added"):
        table.add_column(column)
    for row in rows:
        table.add_row(row["symbol"], row["market"], row["note"] or "", str(row["added_on"]))
    console.print(table)


@app.command()
def dashboard(port: int = typer.Option(8501)) -> None:
    """Launch the local Streamlit dashboard."""
    import subprocess
    import sys
    from pathlib import Path

    app_path = Path(__file__).parent / "ui" / "app.py"
    console.print(f"[green]dashboard[/] http://localhost:{port}")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--server.port",
            str(port),
        ],
        check=False,
    )


if __name__ == "__main__":
    app()
