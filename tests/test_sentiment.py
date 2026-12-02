"""Headline scoring: tone and event flags."""

from __future__ import annotations

from sm.features.sentiment import score_headline


def test_positive_headline():
    score, events = score_headline("Example Corp beats estimates and raises guidance")
    assert score > 0
    assert "guidance_raise" in events


def test_negative_headline():
    score, events = score_headline("Probe ordered into fraud; shares slump")
    assert score < 0
    assert "probe" in events
    assert "fraud" in events


def test_neutral_headline():
    score, events = score_headline("Board meeting scheduled for Friday")
    assert score == 0
    assert events == []


def test_event_phrases_are_specific():
    _, events = score_headline("Company announces buyback and dividend")
    assert "buyback" in events
    assert "dividend" in events
