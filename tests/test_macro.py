"""Macro stress direction and transmission thresholds."""

from __future__ import annotations

from sm.features.macro import stress_score, transmission


def test_stress_rises_with_positive_zscores():
    assert stress_score([1, 1, 1, 1]) > 50
    assert stress_score([-1, -1, -1, -1]) < 50
    assert stress_score([]) is None


def test_transmission_inr_and_crude():
    result = {
        "series": {
            "USDINR": {"change_1m": 0.02},
            "BRENT": {"change_1m": 0.06},
            "US10Y": {"change_1m": 0.30},
        }
    }
    keys = {(note["direction"], note["reason"]) for note in transmission(result)}
    assert ("tailwind", "INR weaker") in keys
    assert ("headwind", "import costs") in keys
    assert ("headwind", "crude higher") in keys
    assert ("headwind", "US yields +25bps") in keys


def test_transmission_quiet_when_calm():
    result = {
        "series": {
            "USDINR": {"change_1m": 0.0},
            "BRENT": {"change_1m": 0.0},
            "US10Y": {"change_1m": 0.0},
        }
    }
    assert transmission(result) == []
