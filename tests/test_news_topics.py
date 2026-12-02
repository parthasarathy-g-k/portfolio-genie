"""Macro news topic registry. No network calls."""

from __future__ import annotations

import pytest

from sm.connectors.news import MACRO_REQUIRE, MACRO_TOPICS, fetch_macro


def test_macro_topics_have_queries_and_locales():
    assert {"fed", "rbi", "china", "tech_policy", "crypto"} <= set(MACRO_TOPICS)
    for query, hl, gl in MACRO_TOPICS.values():
        assert query
        assert hl in {"en-IN", "en-US"}
        assert gl in {"IN", "US"}
    assert set(MACRO_REQUIRE) == set(MACRO_TOPICS)
    for tokens in MACRO_REQUIRE.values():
        assert tokens


def test_unknown_topic_raises_before_any_request():
    with pytest.raises(ValueError, match="known"):
        fetch_macro("astrology")
