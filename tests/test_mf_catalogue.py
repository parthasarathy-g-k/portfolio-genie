"""AMFI catalogue pre-filter."""

from __future__ import annotations

from sm.connectors.amfi import filter_equity_schemes, is_domestic_equity


def _scheme(code: str, name: str) -> dict:
    return {"scheme_code": code, "scheme_name": name}


def test_keeps_direct_growth_equity():
    rows = [_scheme("1", "Example Flexi Cap Fund - Direct Plan - Growth")]
    assert [r["scheme_code"] for r in filter_equity_schemes(rows)] == ["1"]


def test_domestic_check_rejects_gold_and_us_feeders():
    assert not is_domestic_equity("Axis Gold Fund - Direct Plan - Growth")
    assert not is_domestic_equity("Axis NASDAQ 100 FoF - Direct Plan - Growth")
    assert is_domestic_equity("DSP Value Fund - Direct Plan - Growth")


def test_drops_regular_plan():
    rows = [_scheme("2", "Example Flexi Cap Fund - Regular Plan - Growth")]
    assert filter_equity_schemes(rows) == []


def test_drops_idcw():
    rows = [_scheme("3", "Example Flexi Cap Fund - Direct Plan - IDCW")]
    assert filter_equity_schemes(rows) == []


def test_drops_debt_and_liquid():
    rows = [
        _scheme("4", "Example Liquid Fund - Direct Plan - Growth"),
        _scheme("5", "Example Gilt Fund - Direct Plan - Growth"),
        _scheme("6", "Example Corporate Bond Fund - Direct Plan - Growth"),
    ]
    assert filter_equity_schemes(rows) == []


def test_drops_fund_of_fund_by_default():
    rows = [_scheme("7", "Example Diversified Equity Alpha Fund of Fund - Direct Plan - Growth")]
    assert filter_equity_schemes(rows) == []
    assert len(filter_equity_schemes(rows, include_fof=True)) == 1


def test_gold_fund_of_fund_is_never_equity():
    rows = [_scheme("10", "Example Gold Fund of Fund - Direct Plan - Growth")]
    assert filter_equity_schemes(rows, include_fof=True) == []


def test_drops_non_equity_without_keyword():
    rows = [_scheme("8", "Some Arbitrary Scheme - Direct Plan - Growth")]
    assert filter_equity_schemes(rows) == []


def test_drops_gold_and_overseas_equity_named_schemes():
    rows = [
        _scheme("11", "Example Gold Value Fund - Direct Plan - Growth"),
        _scheme("12", "Example NASDAQ 100 Index Fund - Direct Plan - Growth"),
        _scheme("13", "Example US Specific Equity Fund - Direct Plan - Growth"),
        _scheme("14", "Example Global Innovation Fund - Direct Plan - Growth"),
    ]
    assert filter_equity_schemes(rows, include_fof=True) == []


def test_keeps_domestic_index_fund():
    rows = [_scheme("15", "Example Nifty 50 Index Fund - Direct Plan - Growth")]
    assert [r["scheme_code"] for r in filter_equity_schemes(rows)] == ["15"]


def test_deduplicates_by_code():
    rows = [
        _scheme("9", "Example Large Cap Fund - Direct Plan - Growth"),
        _scheme("9", "Example Large Cap Fund - Direct Plan - Growth"),
    ]
    assert len(filter_equity_schemes(rows)) == 1
