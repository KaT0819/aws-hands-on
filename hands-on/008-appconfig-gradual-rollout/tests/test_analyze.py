# 記録から、影響を受けた人の数と、時間と、新旧の入れ替わりを数える処理のテスト。
import pytest

from rollout import analyze
from rollout.sender import Record


def rec(at, user, calculation, status="ok", env="e1"):
    return Record(at=at, user_id=user, rank="guest", status=status, calculation=calculation,
                  version="1", environment_id=env, discount=0, error=None)


def test_impact_counts_people_not_orders():
    # 同じ人が 2 回エラーになっても、影響を受けた人は 1 人と数える。
    records = [rec(101, "a", "new", "error"), rec(111, "a", "new", "error"), rec(112, "b", "new"), rec(113, "c", "old")]
    impact = analyze.impact(records, started_at=100)
    assert (impact.orders, impact.error_orders, impact.error_users, impact.new_users) == (4, 2, 1, 2)
    assert (impact.first_new, impact.first_error, impact.last_error, impact.last_new) == (1, 1, 11, 12)


def test_impact_without_any_error():
    impact = analyze.impact([rec(101, "a", "old")], started_at=100)
    assert (impact.error_users, impact.first_error, impact.last_error, impact.first_new) == (0, None, None, None)


def test_impact_ignores_orders_before_start():
    # 公開を始める前の注文は、影響に数えない。
    impact = analyze.impact([rec(99, "a", "old"), rec(101, "b", "old")], started_at=100)
    assert impact.orders == 1


def test_throttled_orders_make_run_invalid():
    # スロットリングが起きた回は、結果に混ぜずに測り直す。
    assert analyze.impact([rec(101, "a", None, "throttled")], started_at=100).valid is False
    assert analyze.impact([rec(101, "a", "old")], started_at=100).valid is True


@pytest.mark.parametrize(("sequence", "switches", "backward"), [
    (["old", "old"], 0, 0),
    (["old", "new", "new"], 1, 0),
    (["old", "new", "old", "new"], 3, 1),
])
def test_switches_of_one_person(sequence, switches, backward):
    records = [rec(100 + i, "a", calculation) for i, calculation in enumerate(sequence)]
    result = analyze.switches(records)
    assert (result.switches["a"], result.backward["a"]) == (switches, backward)


def test_switches_sorted_by_time_and_split_by_user():
    records = [rec(103, "a", "new"), rec(101, "a", "old"), rec(102, "b", "new"), rec(104, "b", "old")]
    result = analyze.switches(records)
    assert result.flapped_users == ["b"]


def test_flapped_users_empty_when_everyone_moves_forward():
    records = [rec(101, "a", "old"), rec(102, "a", "new"), rec(103, "b", "new")]
    assert analyze.switches(records).flapped_users == []


def test_switches_ignore_records_after_rollback():
    # 自動で戻ったあとに全員が古い計算へ戻るのは、入れ替わりに数えない。
    records = [rec(101, "a", "new"), rec(102, "a", "new"), rec(131, "a", "old")]
    assert analyze.switches(records, until=130).flapped_users == []
    assert analyze.switches(records).flapped_users == ["a"]


def test_switches_ignore_records_before_start():
    # 前の公開の設定が Agent に残っていて、公開の前に新しい計算から古い計算へ戻った分は、入れ替わりに数えない。
    records = [rec(80, "a", "new"), rec(90, "a", "old"), rec(101, "a", "old"), rec(120, "a", "new")]
    result = analyze.switches(records, since=100)
    assert (result.flapped_users, result.switches["a"]) == ([], 1)
    assert analyze.switches(records).flapped_users == ["a"]


def test_events_are_relative_to_start_and_sorted():
    # AppConfig の EventLog は新しい順に返るため、古い順に並べ直す。
    log = [
        {"EventType": "ROLLBACK_STARTED", "TriggeredBy": "CLOUDWATCH_ALARM", "Description": "alarm", "OccurredAt": 130.0},
        {"EventType": "DEPLOYMENT_STARTED", "TriggeredBy": "USER", "Description": "start", "OccurredAt": 100.5},
    ]
    events = analyze.events(log, started_at=100)
    assert [(event.offset, event.type) for event in events] == [(0.5, "DEPLOYMENT_STARTED"), (30.0, "ROLLBACK_STARTED")]


def test_share_of_new_per_bucket():
    # 30 秒ごとに、新しい計算が返った注文の割合を出す（図に使う）。
    records = [rec(101, "a", "old"), rec(102, "b", "new"), rec(131, "a", "new")]
    assert analyze.share_of_new(records, started_at=100, bucket=30) == [(0, 0.5, 0), (30, 1.0, 0)]


def test_offset_of_event_type():
    log = [{"EventType": "ROLLBACK_COMPLETED", "OccurredAt": 130.0}, {"EventType": "ROLLBACK_STARTED", "OccurredAt": 129.0}]
    events = analyze.events(log, started_at=100)
    assert analyze.offset_of(events, "ROLLBACK_STARTED") == 29.0
    assert analyze.offset_of(events, "DEPLOYMENT_COMPLETED") is None


def test_events_at_same_time_keep_order_of_occurrence():
    # 一瞬で終わる公開では、開始と完了の時刻が同じになる。その場合も、開始を先に並べる。
    log = [{"EventType": "DEPLOYMENT_COMPLETED", "OccurredAt": 102.0}, {"EventType": "DEPLOYMENT_STARTED", "OccurredAt": 102.0}]
    assert [event.type for event in analyze.events(log, 100)] == ["DEPLOYMENT_STARTED", "DEPLOYMENT_COMPLETED"]
