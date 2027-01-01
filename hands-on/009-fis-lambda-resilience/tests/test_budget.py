# 実験のアクションの分数のテスト。
from datetime import datetime, timedelta, timezone

import pytest

from fis_check.budget import action_minutes, check_budget, parse_duration_minutes, reserve, settle, used_minutes

START = datetime(2027, 1, 1, tzinfo=timezone.utc)


def after(seconds):
    return START + timedelta(seconds=seconds)


def test_minutes_are_rounded_to_the_nearest():
    # 料金の説明と同じく、最も近い分に丸める。3 分の実験は、実際には 180 秒より少し長く動く。
    assert action_minutes(START, after(180.7)) == 3
    assert action_minutes(START, after(150)) == 3
    assert action_minutes(START, after(149)) == 2
    # 30 秒より短くても、1 分と数える。
    assert action_minutes(START, after(5)) == 1


def test_duration_of_the_template():
    assert parse_duration_minutes("PT3M") == 3
    assert parse_duration_minutes("PT90S") == 2
    with pytest.raises(ValueError):
        parse_duration_minutes("3 minutes")


def test_used_minutes_is_the_sum_of_the_ledger():
    assert used_minutes([{"minutes": 3}, {"minutes": 2}]) == 5
    assert used_minutes([]) == 0


def test_budget_includes_the_next_experiment():
    check_budget(used=27, planned=3, limit=30)
    with pytest.raises(RuntimeError, match="30"):
        check_budget(used=28, planned=3, limit=30)


def test_planned_minutes_count_until_the_experiment_is_settled():
    # 途中で中断しても、始めた実験の分数が合計から漏れないように、予定の分数を先に入れておく。
    ledger = [{"label": "a", "status": "completed", "minutes": 3}]
    reserved = reserve(ledger, "b", 5)
    assert used_minutes(reserved) == 8
    assert reserved[-1]["status"] == "started"
    # 終わったら、実績で置き換える。
    assert settle(reserved, "stopped", 1) == ledger + [{"label": "b", "status": "stopped", "minutes": 1}]
    # 元の一覧は変えない。
    assert len(ledger) == 1
