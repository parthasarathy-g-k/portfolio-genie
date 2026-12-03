"""Local dashboard. Run with: uv run sm dashboard"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from sm.db import query
from sm.features import alternatives
from sm.features import exposure as exposure_engine
from sm.features import flows as flows_engine
from sm.features import macro as macro_engine
from sm.features import regime as regime_engine
from sm.importers import indmoney
from sm.importers import mf as mf_importer
from sm.portfolio import allocation, fund_allocation, us_allocation
from sm.portfolio import report as portfolio_report
from sm.research import events as events_engine
from sm.scoring import fundamental as fundamental_scoring
from sm.scoring import technical as technical_scoring

st.set_page_config(page_title="Investment Intelligence", layout="wide")


@st.cache_data(ttl=120)
def networth() -> tuple[pd.DataFrame, float | None]:
    equity = allocation.holdings_total() or 0.0
    equity_invested = allocation.holdings_invested() or 0.0

    funds = mf_importer.valuation()
    fund_value = sum(row["value"] for row in funds)
    fund_invested = sum(row["invested"] for row in funds)

    usdinr = None
    try:
        usdinr = macro_engine.analyse()["series"]["USDINR"]["value"]
    except Exception:  # noqa: BLE001, S110 - FX is optional
        pass
    us_rows = indmoney.summary(usdinr=usdinr)
    us_value = sum(row["value_inr"] or 0 for row in us_rows)
    us_invested = sum((row["invested"] or 0) * (usdinr or 0) for row in us_rows)

    frame = pd.DataFrame(
        [
            {"sleeve": "Indian equity", "invested": equity_invested, "value": equity},
            {"sleeve": "Mutual funds", "invested": fund_invested, "value": fund_value},
            {"sleeve": "US holdings", "invested": us_invested, "value": us_value},
        ]
    )
    frame["P&L"] = frame["value"] - frame["invested"]
    frame["P&L%"] = frame.apply(
        lambda row: (row["P&L"] / row["invested"] * 100) if row["invested"] else 0.0,
        axis=1,
    )
    return frame, usdinr


def overview() -> None:
    st.title("Investment Intelligence")
    frame, usdinr = networth()
    total = frame["value"].sum()
    invested = frame["invested"].sum()
    pnl = total - invested

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Net worth", f"₹{total:,.0f}")
    col2.metric("P&L", f"₹{pnl:,.0f}", f"{(pnl / invested * 100) if invested else 0:+.1f}%")
    col3.metric("Invested", f"₹{invested:,.0f}")

    regime = regime_engine.latest(1)
    if not regime.is_empty():
        row = regime.to_dicts()[0]
        col4.metric("Regime", str(row["state"]), f"score {row['score']:.0f}")
    else:
        col4.metric("Regime", "unknown")

    st.subheader("Sleeves")
    st.dataframe(
        frame.assign(
            value=frame["value"].round(0),
            invested=frame["invested"].round(0),
            **{"P&L": frame["P&L"].round(0), "P&L%": frame["P&L%"].round(1)},
        ),
        hide_index=True,
        use_container_width=True,
    )
    st.bar_chart(frame.set_index("sleeve")["value"])

    left, right = st.columns(2)
    with left:
        st.subheader("Macro")
        try:
            macro = macro_engine.analyse()
            st.metric("Stress", f"{macro['stress']:.0f}", macro["label"])
            series = pd.DataFrame(macro["series"]).T.reset_index()
            series.columns = ["series", "value", "1m", "3m", "percentile", "z"]
            st.dataframe(series, hide_index=True, use_container_width=True)
        except Exception as exc:  # noqa: BLE001
            st.warning(f"macro unavailable: {exc}")

    with right:
        st.subheader("FII / DII")
        flows = flows_engine.snapshot()
        st.metric("Positioning", flows["label"], f"{flows['days']} session(s)")
        st.write(
            {
                "FII latest (₹ cr)": flows["fii_latest"],
                "DII latest (₹ cr)": flows["dii_latest"],
            }
        )
        if usdinr:
            st.caption(f"USD/INR {usdinr:.2f}")

    st.subheader("Macro context")
    try:
        summary = alternatives.macro_context_summary(3650)
        if not summary:
            st.info("No macro context imported. See docs/MACRO_RESEARCH_PROMPT.md.")
        else:
            st.dataframe(pd.DataFrame(summary), hide_index=True, use_container_width=True)
            recent = pd.DataFrame(alternatives.macro_context(days=1095, limit=12))
            recent["value"] = [
                alternatives.format_value(value, unit)
                for value, unit in zip(recent["value"], recent["unit"])
            ]
            st.dataframe(
                recent[
                    [
                        "event_date",
                        "dimension",
                        "country",
                        "series",
                        "value",
                        "stance",
                        "note",
                    ]
                ],
                hide_index=True,
                use_container_width=True,
            )
    except Exception as exc:  # noqa: BLE001
        st.warning(f"macro context unavailable: {exc}")

    st.subheader("Symbol exposure map")
    try:
        mapped = exposure_engine.build(days=1095)[:12]
        if not mapped:
            st.info("No symbol-linked macro rows yet.")
        else:
            frame = pd.DataFrame(mapped)[
                ["symbol", "theme", "events", "evidence", "tilt", "direction", "latest"]
            ]
            frame["theme"] = frame["theme"].str.replace("_", " ")
            frame["evidence"] = (frame["evidence"] * 100).round(0)
            frame["tilt"] = frame["tilt"].round(2)
            st.dataframe(frame, hide_index=True, use_container_width=True)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"exposure map unavailable: {exc}")


def equity_page() -> None:
    st.header("Indian equity")
    frame = portfolio_report.positions()
    if frame.is_empty():
        st.info("No equity positions.")
        return
    st.dataframe(frame.to_pandas(), hide_index=True, use_container_width=True)

    if st.button("Compute ERC rebalance", key="eq_risk"):
        try:
            result = allocation.build(
                "NIFTY 50",
                universe_mode="current",
                constraints=allocation.Constraints(single_cap=0.15),
            )
            current = result["current"] or {}
            rows = []
            for symbol in sorted(set(result["weights"]) | set(current)):
                target = result["weights"].get(symbol, 0.0)
                cur = current.get(symbol, 0.0)
                rows.append(
                    {
                        "symbol": symbol,
                        "current%": round(cur * 100, 1),
                        "target%": round(target * 100, 1),
                        "delta": round((target - cur) * 100, 1),
                    }
                )
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            st.caption(
                f"deploy {result['deploy'] * 100:.0f}% · cash {result['cash'] * 100:.0f}% · "
                f"vol {result['metrics']['vol'] * 100:.1f}%"
            )
            if result.get("excluded"):
                st.warning("Excluded (bad/missing history): " + ", ".join(result["excluded"]))
        except Exception as exc:  # noqa: BLE001
            st.error(str(exc))


def funds_page() -> None:
    st.header("Mutual funds")
    rows = mf_importer.valuation()
    if not rows:
        st.info("No fund positions.")
        return
    frame = pd.DataFrame(rows)
    st.dataframe(frame, hide_index=True, use_container_width=True)

    if st.button("Compute fund ERC", key="mf_risk"):
        try:
            result = fund_allocation.build()
            table = pd.DataFrame(
                [
                    {
                        "fund": row["scheme_name"],
                        "current%": round(row["current"] * 100, 1),
                        "target%": round(row["target"] * 100, 1),
                        "delta": round(row["delta"] * 100, 1),
                    }
                    for row in result["funds"][:15]
                ]
            )
            st.dataframe(table, hide_index=True, use_container_width=True)
            st.caption(
                f"vol {result['metrics']['vol'] * 100:.1f}% · "
                f"effective N {result['metrics']['effective_n']:.1f}"
            )
        except Exception as exc:  # noqa: BLE001
            st.error(str(exc))


def us_page() -> None:
    st.header("US holdings")
    usdinr = None
    try:
        usdinr = macro_engine.analyse()["series"]["USDINR"]["value"]
    except Exception:  # noqa: BLE001, S110 - FX is optional
        pass
    rows = indmoney.summary(usdinr=usdinr)
    if not rows:
        st.info("No US positions.")
        return
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    if st.button("Compute US ERC", key="us_risk"):
        try:
            result = us_allocation.build()
            table = pd.DataFrame(
                [
                    {
                        "symbol": row["symbol"],
                        "current%": round(row["current"] * 100, 1),
                        "target%": round(row["target"] * 100, 1),
                        "delta": round(row["delta"] * 100, 1),
                    }
                    for row in result["positions"][:20]
                ]
            )
            st.dataframe(table, hide_index=True, use_container_width=True)
            st.caption(
                f"vol {result['metrics']['vol'] * 100:.1f}% · "
                f"effective N {result['metrics']['effective_n']:.1f}"
            )
        except Exception as exc:  # noqa: BLE001
            st.error(str(exc))


def research_page() -> None:
    st.header("Research")
    col1, col2 = st.columns([2, 1])
    symbol = col1.text_input("Symbol", "EXAMPLE")
    market = col2.selectbox("Market", ["IN", "US"])
    if not st.button("Analyze"):
        return

    try:
        fundamentals = fundamental_scoring.run([symbol], "INR" if market == "IN" else "USD")
        if fundamentals:
            st.subheader("Fundamental")
            st.json(fundamentals[0])
        else:
            st.warning("No fundamentals in the warehouse.")
    except Exception as exc:  # noqa: BLE001
        st.warning(f"fundamental: {exc}")

    try:
        technical = technical_scoring.run(symbol, market=market)
        st.subheader("Technical")
        st.json(technical)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"technical: {exc}")

    try:
        context = alternatives.macro_context(symbol=symbol, days=1095, limit=25)
        st.subheader("Macro context")
        if context:
            frame = pd.DataFrame(context)
            frame["value"] = [
                alternatives.format_value(value, unit)
                for value, unit in zip(frame["value"], frame["unit"])
            ]
            st.dataframe(
                frame[
                    [
                        "event_date",
                        "dimension",
                        "country",
                        "series",
                        "value",
                        "stance",
                        "note",
                    ]
                ],
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.caption("No macro events linked to this symbol.")
    except Exception as exc:  # noqa: BLE001
        st.warning(f"macro context: {exc}")

    try:
        mapped = [
            row for row in exposure_engine.build(days=1095) if row["symbol"] == symbol.upper()
        ]
        st.subheader("Exposure map")
        if mapped:
            frame = pd.DataFrame(mapped)[
                ["theme", "events", "evidence", "tilt", "direction", "latest"]
            ]
            frame["theme"] = frame["theme"].str.replace("_", " ")
            frame["evidence"] = (frame["evidence"] * 100).round(0)
            frame["tilt"] = frame["tilt"].round(2)
            st.dataframe(frame, hide_index=True, use_container_width=True)
        else:
            st.caption("No symbol-linked macro themes.")
    except Exception as exc:  # noqa: BLE001
        st.warning(f"exposure map: {exc}")


def history_page() -> None:
    st.header("Event history")
    st.caption(
        "Base rates, not forecasts. CAR is the return net of what Nifty "
        "predicted for the stock. Fewer than 20 independent units is not evidence."
    )

    left, right = st.columns([1, 2])
    with left:
        symbol = st.text_input("Symbol", value="EXAMPLE").strip().upper()
        window = st.slider("Reaction window (trading days)", 1, 60, 20)

    records = []
    if symbol:
        try:
            items = events_engine.symbol_history(symbol, window)
        except Exception as exc:  # noqa: BLE001
            st.warning(f"reactions: {exc}")
            items = []
        for item in items:
            event, measured = item["event"], item["reaction"]
            if measured is None:
                continue
            records.append(
                {
                    "date": event["event_date"],
                    "category": event.get("category"),
                    "car": round(measured["car"] * 100, 2),
                    "raw": round(measured["raw"] * 100, 2),
                    "nifty": round(measured["benchmark"] * 100, 2),
                }
            )

    with right:
        if records:
            frame = pd.DataFrame(records)
            st.subheader(f"{symbol} · {len(frame)} events")
            st.dataframe(frame, hide_index=True, use_container_width=True)
            chart = frame.sort_values("date").set_index("date")["car"]
            st.bar_chart(chart)
        elif symbol:
            st.info("No events with price coverage for this symbol.")

    if records:
        summary = (
            pd.DataFrame(records)
            .groupby("category")["car"]
            .agg(events="count", mean_car="mean")
            .reset_index()
        )
        st.subheader("By category")
        st.dataframe(summary, hide_index=True, use_container_width=True)

    st.subheader("Upcoming events")
    upcoming = sorted(
        events_engine.upcoming(30),
        key=lambda row: (events_engine.priority(row), row["event_date"]),
    )
    if not upcoming:
        st.caption("No scheduled events in the store.")
    else:
        frame = pd.DataFrame(
            [
                {
                    "date": row["event_date"],
                    "category": row.get("category"),
                    "symbol": row.get("symbol") or "market",
                    "title": row.get("title"),
                }
                for row in upcoming[:40]
            ]
        )
        st.dataframe(frame, hide_index=True, use_container_width=True)


def health_page() -> None:
    st.header("Data health")
    frame = query(
        """
        SELECT dataset, rows, max_date, status, note, ts
        FROM data_health ORDER BY ts DESC LIMIT 40
        """
    )
    if frame.is_empty():
        st.info("No health records yet.")
    else:
        st.dataframe(frame.to_pandas(), hide_index=True, use_container_width=True)


PAGES = {
    "Overview": overview,
    "Indian equity": equity_page,
    "Mutual funds": funds_page,
    "US": us_page,
    "Research": research_page,
    "History": history_page,
    "Data health": health_page,
}

with st.sidebar:
    st.title("Investments")
    choice = st.radio("Page", list(PAGES))
    st.caption("Personal research. Not investment advice.")

PAGES[choice]()
