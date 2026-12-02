"""Assemble a single research note from the stored evidence.

The note is deliberately explicit about what it does not know: which universes
are only partly covered, that the rankings have no measured predictive power,
and which sleeves are price-only (commodities) rather than fundamentals-based.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from ..features import macro as macro_engine
from ..features import regime as regime_engine
from ..features import us_regime as us_regime_engine
from . import events as events_engine
from . import highrisk, screen


def _regime_lines() -> list[str]:
    lines = []
    for label, loader in (
        ("India", regime_engine.run),
        ("US", us_regime_engine.run),
    ):
        try:
            row = loader()
        except Exception:  # noqa: BLE001 - a missing tape should not kill the note
            lines.append(f"- {label}: unavailable")
            continue
        breadth = row.get("breadth")
        lines.append(
            f"- {label}: **{row['state']}** · score {row['score']:.0f}"
            + (f" · breadth {breadth:.0f}%" if breadth is not None else "")
        )
    return lines


def _macro_lines() -> list[str]:
    try:
        result = macro_engine.analyse()
    except ValueError:
        return ["- macro series unavailable"]
    return [f"- stress {result['stress']:.0f} ({result['label']})"]


def _equity_section(market: str, label: str, limit: int = 12) -> list[str]:
    try:
        rows = screen.equities(market=market, limit=limit)
    except ValueError as exc:
        return [f"_Unavailable: {exc}_", ""]
    if not rows:
        return ["_No name passed the quality and data filters._", ""]

    lines = [
        "| symbol | industry | tier | quality | val | ROE% | PE | 1y | vs200 | policy |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {sym} | {ind} | {tier} | {q:.0f} | {val} | {roe} | {pe} | {r1y} | {d200} | {pol} |".format(
                sym=row["symbol"],
                ind=(row["industry"] or "-")[:18],
                tier=row["tier"],
                q=row["composite"],
                val=f"{row['valuation']:.0f}" if row["valuation"] is not None else "-",
                roe=f"{row['roe']:.0f}" if row["roe"] is not None else "-",
                pe=f"{row['pe']:.0f}" if row["pe"] is not None else "-",
                r1y=f"{row['ret_1y'] * 100:+.0f}%" if row["ret_1y"] is not None else "-",
                d200=f"{row['dist_sma200'] * 100:+.0f}%" if row["dist_sma200"] is not None else "-",
                pol=row["policy_events"] or "-",
            )
        )
    lines.append("")
    lines.append("**Evidence behind the top names**")
    lines.append("")
    for row in rows[:6]:
        lines.append(f"- **{row['symbol']}** — {row['reason']}")
    lines.append("")
    return lines


def _fund_section() -> list[str]:
    rows = screen.funds(limit=8)
    if not rows:
        return ["_No fund scores. Run `sm mf-score`._", ""]
    lines = [
        "| fund | category | 1y | 3y | maxDD | Sharpe | score | note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {name} | {cat} | {r1} | {r3} | {dd} | {sh} | {score} | {note} |".format(
                name=(row["scheme_name"] or row["scheme_code"])[:34],
                cat=(row.get("category") or "-")[:26],
                r1=f"{row['cagr_1y'] * 100:+.0f}%" if row["cagr_1y"] is not None else "-",
                r3=f"{row['cagr_3y'] * 100:+.0f}%" if row["cagr_3y"] is not None else "-",
                dd=f"{row['max_dd'] * 100:.0f}%" if row["max_dd"] is not None else "-",
                sh=f"{row['sharpe']:.2f}" if row["sharpe"] is not None else "-",
                score=f"{row['score']:.0f}" if row["score"] is not None else "-",
                note=row["note"],
            )
        )
    lines.append("")
    return lines


def _commodity_section() -> list[str]:
    rows = screen.commodities()
    lines = ["| tracker | kind | last | vs200 | 1y | note |", "|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(
            "| {sym} | {kind} | {last} | {d200} | {r1} | {note} |".format(
                sym=row["symbol"],
                kind=row["kind"],
                last=f"{row['close']:,.1f}" if row.get("close") is not None else "-",
                d200=f"{row['dist_sma200'] * 100:+.0f}%"
                if row.get("dist_sma200") is not None
                else "-",
                r1=f"{row['ret_1y'] * 100:+.0f}%" if row.get("ret_1y") is not None else "-",
                note=row["note"] or "",
            )
        )
    lines.append("")
    return lines


def _highrisk_table(rows: list[dict], title: str) -> list[str]:
    if not rows:
        return [f"_Nothing in {title}._", ""]
    lines = [
        "| symbol | name | tier | quality | ROE% | PE | vol | maxDD | flags |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {sym} | {name} | {tier} | {q} | {roe} | {pe} | {vol} | {dd} | {flags} |".format(
                sym=row["symbol"],
                name=(row.get("company") or "")[:20],
                tier=row.get("tier") or "-",
                q=f"{row['composite']:.0f}" if row.get("composite") is not None else "-",
                roe=f"{row['roe']:.0f}" if row.get("roe") is not None else "-",
                pe=f"{row['pe']:.0f}" if row.get("pe") is not None else "-",
                vol=f"{row['vol_1y'] * 100:.0f}%" if row.get("vol_1y") is not None else "-",
                dd=f"{row['max_dd_1y'] * 100:.0f}%" if row.get("max_dd_1y") is not None else "-",
                flags=", ".join(row.get("flags") or []),
            )
        )
    lines.append("")
    return lines


def _event_table(rows: list[dict], limit: int = 12, recent: bool = False) -> list[str]:
    if not rows:
        return ["_Nothing scheduled or recent._", ""]
    if recent:
        rows = sorted(
            rows,
            key=lambda row: (
                events_engine.priority(row),
                -row["event_date"].toordinal(),
            ),
        )
    else:
        rows = sorted(
            rows,
            key=lambda row: (events_engine.priority(row), row["event_date"]),
        )
    lines = [
        "| date | category | type | symbol | title |",
        "|---|---|---|---|---|",
    ]
    for row in rows[:limit]:
        lines.append(
            "| {date} | {cat} | {typ} | {sym} | {title} |".format(
                date=row["event_date"],
                cat=(row.get("category") or "")[:14],
                typ=(row.get("event_type") or "")[:18],
                sym=row.get("symbol") or "market",
                title=(row.get("title") or "").replace("|", "/")[:60],
            )
        )
    lines.append("")
    return lines


def _study_table(category: str, event_type: str | None, window: int) -> list[str]:
    try:
        result = events_engine.study(category=category, event_type=event_type, window=window)
    except ValueError as exc:
        return [f"_Unavailable: {exc}_", ""]
    label = event_type or category
    return [
        "| study | units | mean | hit | cluster t | verdict |",
        "|---|---|---|---|---|---|",
        "| {label} {window}d | {units} | {mean} | {hit} | {t} | {verdict} |".format(
            label=label,
            window=window,
            units=result["units"],
            mean=f"{result['mean_car'] * 100:+.2f}%" if result["mean_car"] is not None else "-",
            hit=f"{result['hit_rate'] * 100:.0f}%" if result["hit_rate"] is not None else "-",
            t=f"{result['t_cluster']:+.2f}" if result["t_cluster"] is not None else "-",
            verdict=result["verdict"],
        ),
        "",
    ]


def build(limit: int = 12) -> Path:
    today = dt.date.today()
    stats = screen.coverage()

    lines = [
        f"# Research note — {today}",
        "",
        (
            "> **Read this first.** These are ranked *research candidates*, not buy "
            "calls. Walk-forward tests found no predictive edge in the technical "
            "ranker (IC −0.03) and a fundamental edge that decayed to +0.02 in the "
            "second half of the sample. The ranks tell you what to investigate; "
            "they do not tell you what will go up."
        ),
        "",
        "## Data coverage",
        "",
        (
            f"- India: {stats['IN']['priced_symbols']:,} symbols priced, "
            f"{stats['IN']['scored_symbols']:,} with fundamentals, "
            f"out of {stats['IN']['nifty500_constituents']:,} Nifty 500 constituents."
        ),
        (
            f"- US: {stats['US']['priced_symbols']:,} symbols priced, "
            f"{stats['US']['scored_symbols']:,} with fundamentals."
        ),
        "",
        "## Regime",
        "",
    ]
    lines += _regime_lines()
    lines += ["", "## Macro", ""]
    lines += _macro_lines()

    lines += ["", "## Upcoming events", ""]
    lines += _event_table(events_engine.upcoming(30))

    lines += ["## Recent events", ""]
    lines += _event_table(events_engine.recent(14), limit=14, recent=True)

    lines += ["", "## India equity candidates", ""]
    lines += _equity_section("IN", "India", limit)

    lines += ["## US equity candidates", ""]
    lines += _equity_section("US", "US", limit)

    lines += ["## Mutual funds", ""]
    lines += _fund_section()

    lines += ["## Commodities", ""]
    lines += _commodity_section()

    lines += [
        "## High-risk sleeves",
        "",
        (
            f"Ceilings: {highrisk.MAX_SINGLE_WEIGHT:.0%} per name, "
            f"{highrisk.MAX_SLEEVE_WEIGHT:.0%} of the portfolio across all of them."
        ),
        "",
        "### Niche — small & mid cap",
        "",
    ]
    try:
        lines += _highrisk_table(highrisk.niche(limit), "niche")
    except ValueError as exc:
        lines += [f"_Unavailable: {exc}_", ""]

    lines += ["### Listed startups", ""]
    try:
        lines += _highrisk_table(highrisk.startups(limit), "startups")
    except ValueError as exc:
        lines += [f"_Unavailable: {exc}_", ""]

    lines += ["### Policy-linked", ""]
    try:
        lines += _highrisk_table(highrisk.policy_linked("IN", limit), "policy")
    except ValueError as exc:
        lines += [f"_Unavailable: {exc}_", ""]

    lines += ["### Congressional flow (US)", ""]
    flow = highrisk.congress_flow(limit=limit)
    if flow:
        lines += ["| ticker | buys | sells | net $ |", "|---|---|---|---|"]
        for row in flow:
            lines.append(
                f"| {row['symbol']} | {row['buys']} | {row['sells']} | {row['net']:+,.0f} |"
            )
        lines.append("")
    else:
        lines += ["_No congressional trades ingested._", ""]

    lines += [
        "## Event studies",
        "",
        (
            "Base rates, not forecasts. Units are independent stocks or dates; fewer "
            f"than {events_engine.MIN_UNITS} is not evidence."
        ),
        "",
    ]
    lines += _study_table("policy", None, 20)
    lines += _study_table("rates", "mpc_decision", 1)

    lines += [
        "## What this note cannot tell you",
        "",
        "- **Which stock will outperform.** No validated ranking exists in this data.",
        "- **Anything about unlisted or uncovered names.** Only scored symbols appear.",
        "- **Fund expense ratios.** Not ingested, so the fund table cannot compare cost.",
        "- **Commodity value.** Commodities have no fundamentals; only price position.",
        "",
    ]

    path = Path("reports") / f"research_{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
