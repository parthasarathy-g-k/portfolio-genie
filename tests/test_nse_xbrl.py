"""Indian Ind-AS XBRL parsing: units, annual context, debt composition."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from sm.connectors.nse_fundamentals import parse_instance

FIXTURE = Path(__file__).parent / "fixtures" / "sample_indas.xbrl"


def _row():
    content = FIXTURE.read_bytes()
    row = parse_instance(content, known_at=dt.date(2025, 2, 27))
    assert row is not None
    return row


def test_picks_annual_consolidated_context_not_quarter():
    row = _row()
    assert row["revenue"] == 4000 * 1e6  # annual, not the 1000 quarter
    assert row["fiscal_period"] == "FY"
    assert row["period_end"] == dt.date(2024, 12, 31)
    assert row["known_at"] == dt.date(2025, 2, 27)


def test_declared_rounding_is_applied_not_assumed():
    row = _row()
    assert row["net_income"] == 400 * 1e6
    assert row["total_assets"] == 5000 * 1e6
    assert row["eps_diluted"] == 20  # never scaled


def test_operating_income_and_debt_are_built_from_components():
    row = _row()
    assert row["operating_income"] == (500 + 50) * 1e6  # PBT + finance cost
    assert row["total_debt"] == (100 + 200) * 1e6


def test_financial_filer_does_not_add_finance_cost_back():
    # For a bank or NBFC, interest paid is the cost of the product. Adding it
    # back to pre-tax profit inflates the operating margin to 80%+.
    content = FIXTURE.read_bytes()
    row = parse_instance(content, known_at=dt.date(2025, 2, 27), financial=True)
    assert row is not None
    assert row["operating_income"] is None


def test_shares_derived_from_income_and_eps():
    row = _row()
    assert row["shares_diluted"] == (400 * 1e6) / 20
