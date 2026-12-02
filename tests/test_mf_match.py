"""Fund-name matching must never cross strategy or plan."""

from __future__ import annotations

from sm.importers.mf import _attrs, _tokens, match_scheme


def _c(code: str, name: str) -> dict:
    plan, option = _attrs(name)
    return {"code": code, "name": name, "tokens": _tokens(name), "plan": plan, "option": option}


CAT = [
    _c("1", "Example Mutual Fund - Example Flexi Cap Fund - Direct Plan - Growth"),
    _c("2", "Example Mutual Fund - Example Liquid Fund - Direct Plan - Growth"),
    _c("3", "Sample Mutual Fund - Sample Flexi Cap Fund - Direct Plan - Growth"),
    _c("4", "Example Mutual Fund - Example Flexi Cap Fund - Regular Plan - Growth"),
]


def test_flexi_cap_never_matches_liquid():
    match, score, _ = match_scheme("Example Flexi Cap Fund - Direct Plan - Growth", CAT)
    assert match is not None
    assert match["code"] == "1"
    assert score == 1.0


def test_plan_is_a_hard_filter():
    match, _, _ = match_scheme("Example Flexi Cap Fund - Regular Plan - Growth", CAT)
    assert match is not None
    assert match["code"] == "4"


def test_amc_prefix_does_not_break_match():
    match, _, _ = match_scheme("Sample Flexi Cap Fund - Direct Plan - Growth", CAT)
    assert match is not None
    assert match["code"] == "3"


def test_near_tie_is_rejected():
    cat = [
        _c("a", "X Fund - Direct Plan - Growth"),
        _c("b", "X Fund - Direct Plan - Growth"),
    ]
    match, _, margin = match_scheme("X Fund Direct Growth", cat)
    assert match is None
    assert margin == 0
