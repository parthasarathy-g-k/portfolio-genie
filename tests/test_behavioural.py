"""Insider parsing and delivery classification."""

from __future__ import annotations

from sm.connectors.insider import parse
from sm.features.delivery import classify


def test_insider_keeps_equity_and_drops_adr():
    rows = [
        {
            "secType": "Equity Shares",
            "buyQuantity": "100",
            "buyValue": "15000",
            "sellquantity": "0",
            "sellValue": "0",
            "secAcq": "100",
            "pid": "1",
            "did": "1",
            "company": "X Ltd",
            "acqName": "Promoter A",
            "personCategory": "Promoter",
            "acqfromDt": "01-Jan-2026",
            "intimDt": "02-Jan-2026",
            "acqMode": "Market Purchase",
            "secVal": "15000",
            "remarks": "-",
        },
        {
            "secType": "ADR/GDR/FCCB",
            "buyQuantity": "50",
            "buyValue": "5000",
            "pid": "2",
            "did": "2",
            "acqfromDt": "01-Jan-2026",
        },
    ]
    parsed = parse(rows, "X")
    assert len(parsed) == 1
    record = parsed[0]
    assert record[8] == "BUY"
    assert record[9] == 100
    assert record[10] == 15000


def test_insider_sell_side():
    rows = [
        {
            "secType": "Equity Shares",
            "buyQuantity": "0",
            "buyValue": "0",
            "sellquantity": "40",
            "sellValue": "8000",
            "pid": "3",
            "did": "3",
            "acqfromDt": "05-Jan-2026",
            "acqMode": "Market Sale",
        }
    ]
    record = parse(rows, "X")[0]
    assert record[8] == "SELL"
    assert record[9] == 40
    assert record[10] == 8000


def test_market_sale_is_not_a_buy():
    rows = [
        {
            "secType": "Equity Shares",
            "buyQuantity": "0",
            "buyValue": "0",
            "sellquantity": "0",
            "sellValue": "0",
            "secAcq": "8200",
            "secVal": "10250984",
            "pid": "4",
            "did": "4",
            "acqfromDt": "13-Mar-2026",
            "acqMode": "Market Sale",
            "tdpTransactionType": "-",
        }
    ]
    record = parse(rows, "X")[0]
    assert record[8] == "SELL"
    assert record[9] == 8200
    assert record[10] == 10250984


def test_delivery_classification():
    assert classify(3, 0.02) == "accumulation"
    assert classify(3, -0.02) == "absorption"
    assert classify(-3, 0.02) == "distribution"
    assert classify(0, 0.02) == "neutral"
