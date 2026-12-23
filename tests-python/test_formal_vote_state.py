"""Headline market state follows formal votes; research and legacy rules never do."""
from __future__ import annotations

import pytest

from dashboard.conclusion_engine import formal_vote_state, legacy_futures_note
from dashboard.daily_email import _research_tendency


def _state(bull, bear, available=True, complete=True):
    return formal_vote_state(bull, bear, available=available, ledger_complete=complete)


def _record(direction, scope, economic="pcr", eligible=False, name="選擇權成交量 PCR"):
    return {
        "signal_id": "custom", "economic_signal_id": economic, "signal_identity": name,
        "canonical_direction": direction, "evidence_scope": scope, "formal_vote_eligible": eligible,
    }


@pytest.mark.parametrize("bull,bear", [(b, s) for b in range(4) for s in range(4)])
def test_bullish_or_bearish_headline_requires_matching_net_vote(bull, bear):
    state = _state(bull, bear)
    assert ("偏多" in state) == (bull > bear)
    assert ("偏空" in state) == (bear > bull)


def test_tie_no_signal_and_unavailable_states_are_distinct():
    states = {
        _state(1, 1), _state(0, 0), _state(None, None),
        _state(0, 0, available=False), _state(2, 0, complete=False),
    }
    assert states == {
        "多空抵銷，無明確方向", "無正式訊號", "資料不足／暫不判讀", "歷史 ledger 不完整／暫不判讀",
    }


def test_legacy_rule_is_only_a_nonvoting_footnote():
    assert legacy_futures_note(77.77777778) == "附註（不計票）：外資期貨單日變化偏多方（252日 PR 77.8）"
    assert "中性" in legacy_futures_note(60) and "中性" in legacy_futures_note(40)
    assert "偏空方" in legacy_futures_note(39.9)
    assert legacy_futures_note(None) is None
    assert legacy_futures_note("") is None
    assert legacy_futures_note(float("nan")) is None


def test_three_vintages_of_one_relative_hypothesis_are_one_class():
    lines = _research_tendency([_record("bearish", "relative")] * 3, 1, 1)
    assert lines == ["研究傾向（不計票）：相對偏弱 1 類（選擇權成交量 PCR 3 筆）"]


def test_formal_records_are_excluded_from_research_tendency():
    assert _research_tendency([_record("bullish", "absolute", eligible=True)], 1, 0) == ["研究傾向（不計票）：無"]


def test_only_absolute_research_can_disagree_with_formal_votes():
    relative = _research_tendency([_record("bearish", "relative")], 2, 0)
    absolute = _research_tendency([_record("bearish", "absolute")], 2, 0)
    tied = _research_tendency([_record("bearish", "absolute")], 1, 1)
    assert not any("不一致" in line for line in relative + tied)
    assert any("不一致" in line for line in absolute)
