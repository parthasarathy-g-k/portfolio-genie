"""Parser contracts. No network: fixtures only."""

from __future__ import annotations

import datetime as dt

from sm.connectors.amfi import parse as parse_amfi
from sm.connectors.nse import parse as parse_nse

AMFI_CURRENT = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Large Cap Fund)

Example Mutual Fund

100119;INF000A01001;-;Example Frontline Equity Fund;Growth;NA;512.34;28-Nov-2026
100120;INF000A01002;-;Example Frontline Equity Fund;IDCW;Payout;51.20;28-Nov-2026
100121;INF000A01003;-;Example Bad Fund;Growth;NA;N.A.;28-Nov-2026
"""

AMFI_LEGACY = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date
100122;INF000A01004;-;Legacy Growth Fund;42.10;27-Nov-2026
"""

NSE_SAMPLE = """SYMBOL,SERIES,DATE1,PREV_CLOSE,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,LAST_PRICE,CLOSE_PRICE,AVG_PRICE,TTL_TRD_QNTY,TURNOVER_LACS,NO_OF_TRADES,DELIV_QTY,DELIV_PER
 EXAMPLE,EQ,20-Nov-2026,1500.00,1505.00,1520.00,1495.00,1512.00,1510.50,1509.80,"1,234,567",18654.32,98000,700000,56.70
 SOMEETF,BE,20-Nov-2026,100.00,101.00,102.00,100.00,101.50,101.50,101.20,1000,1.01,10,0,0.00
"""


def test_amfi_current_layout_has_eight_fields():
    frame = parse_amfi(AMFI_CURRENT)
    assert frame.height == 2  # N.A. row dropped
    first = frame.row(0, named=True)
    assert first["scheme_code"] == "100119"
    assert first["nav"] == 512.34
    assert first["nav_date"] == dt.date(2026, 11, 28)
    assert first["isin_growth"] == "INF000A01001"
    assert "Growth" in first["scheme_name"]


def test_amfi_legacy_layout_still_parses():
    frame = parse_amfi(AMFI_LEGACY)
    assert frame.height == 1
    row = frame.row(0, named=True)
    assert row["nav"] == 42.10
    assert row["nav_date"] == dt.date(2026, 11, 27)


def test_nse_filters_to_eq_and_strips_whitespace():
    frame = parse_nse(NSE_SAMPLE)
    assert frame.height == 1
    row = frame.row(0, named=True)
    assert row["isin"] == "NSE:EXAMPLE"
    assert row["trade_date"] == dt.date(2026, 11, 20)
    assert row["close"] == 1510.50
    assert row["volume"] == 1_234_567
    assert row["delivery_pct"] == 56.70
