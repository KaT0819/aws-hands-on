# 費用の見積もりのテスト。
import pytest

from agent_test import estimate


def test_total_without_pilot_uses_local_counts():
    result = estimate.total([500, 600], "gemini-decision-2")
    assert result["tokens"] == 1100 and result["usd"] == pytest.approx(1100 * 0.10 / 1_000_000)


def test_total_adds_the_difference_seen_in_the_pilot():
    # 試した 3 件で、API のトークン数が PC で数えた数より平均 100 多かった場合。
    pilot = [(500, 590), (600, 700), (700, 810)]
    result = estimate.total([500, 600, 700, 800], "jev-1.16.0", pilot)
    assert result["tokens"] == 2600 + 4 * 100
    assert result["usd"] == pytest.approx(3000 * 0.042 / 1_000_000)
