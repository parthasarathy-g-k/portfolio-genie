"""EDGAR parsing and ratio math."""

from __future__ import annotations

import datetime as dt

from sm.connectors.edgar import parse_companyfacts
from sm.features.fundamental import ratios


def _fact(value, period_end, filed, unit="USD", fp="FY", form="10-K"):
    entry = {"end": period_end, "val": value, "fy": 2024, "fp": fp, "form": form, "filed": filed}
    if unit != "shares":
        entry["start"] = "2023-09-30"
    return {"units": {unit: [entry]}}


def test_parse_companyfacts_merges_concepts_into_one_period():
    payload = {
        "cik": 320193,
        "facts": {
            "us-gaap": {
                "Revenues": _fact(1000.0, "2024-09-28", "2024-11-01"),
                "NetIncomeLoss": _fact(100.0, "2024-09-28", "2024-11-01"),
                "Assets": _fact(800.0, "2024-09-28", "2024-11-01"),
                "StockholdersEquity": _fact(500.0, "2024-09-28", "2024-11-01"),
                "EarningsPerShareDiluted": _fact(
                    2.5, "2024-09-28", "2024-11-01", unit="USD/shares"
                ),
            }
        },
    }
    rows = parse_companyfacts(payload, years=10)
    assert len(rows) == 1
    row = rows[0]
    assert row["isin"] == "CIK:0000320193"
    assert row["period_end"] == dt.date(2024, 9, 28)
    assert row["known_at"] == dt.date(2024, 11, 1)
    assert row["revenue"] == 1000.0
    assert row["net_income"] == 100.0
    assert row["equity"] == 500.0
    assert row["eps_diluted"] == 2.5


def test_ratios():
    result = ratios(
        {
            "revenue": 1000,
            "gross_profit": 400,
            "operating_income": 200,
            "net_income": 100,
            "equity": 500,
            "total_assets": 800,
            "total_debt": 100,
            "cfo": 120,
            "capex": 20,
        }
    )
    assert result["gross_margin"] == 40.0
    assert result["operating_margin"] == 20.0
    assert result["net_margin"] == 10.0
    assert result["roe"] == 20.0
    assert result["roa"] == 12.5
    assert result["debt_to_equity"] == 0.2
    assert result["cfo_to_net_income"] == 1.2
    assert result["fcf"] == 100


def test_ratios_handle_missing_inputs():
    result = ratios({"revenue": None, "net_income": None})
    assert result["net_margin"] is None
    assert result["roe"] is None
