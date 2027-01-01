# 実験 1 回の記録を、結果にまとめる処理のテスト。
from datetime import datetime, timezone

from fis_check.calls import Call
from fis_check.experiment import action_period, summarize_run


def utc(seconds):
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def experiment(status="completed", end=1180):
    return {
        "state": {"status": status, "reason": "x"},
        "startTime": utc(995),
        "endTime": utc(end + 2),
        "actions": {"delay": {"startTime": utc(1000), "endTime": utc(end), "state": {"status": status}}},
    }


def call(t, strategy="none", slow=False):
    return Call(strategy, float(t), True, True, 2100.0 if slow else 110.0, 0.0, ("ok",))


def test_action_period_is_read_from_the_action():
    assert action_period(experiment()) == (1000, 1180)


def test_action_that_never_started_has_no_period():
    # 対象が見つからないなどで、アクションが始まらずに終わった実験。
    failed = {"state": {"status": "failed", "reason": "x"}, "actions": {"delay": {"state": {"status": "cancelled"}}}}
    assert action_period(failed) is None


def test_summary_separates_before_during_and_after():
    calls = [call(980), call(990), call(1005), call(1010, slow=True), call(1020, slow=True), call(1100, slow=True), call(1177), call(1185, slow=True), call(1190)]
    result = summarize_run(calls, experiment(), settle_seconds=15, slow_ms=1000)
    # 障害の前: アクションの開始より前の呼び出し。
    assert result["before"]["none"]["count"] == 2
    # 障害の間: 効き始めるのを待つ 15 秒と、終わりの直前の 5 秒を除く。1015 秒から 1175 秒まで。
    assert result["during"]["none"]["count"] == 2
    assert result["during"]["none"]["p50_ms"] == 2100.0
    assert result["onset"] == {"first_affected_s": 10, "last_healthy_s": 5}
    assert result["recovery_s"] == 5
    assert result["status"] == "completed"
    assert result["minutes"] == 3


def test_onset_uses_only_the_unprotected_page():
    # 備えのあるページは遅くならないため、効き始めの判定に使わない。
    calls = [call(1010, slow=True), call(1100, strategy="timeout")]
    assert summarize_run(calls, experiment(), 15, 1000)["onset"]["last_healthy_s"] is None


def test_onset_and_recovery_are_unknown_without_the_unprotected_page():
    # 対策なしの表示を呼んでいなければ、測っていない。0 秒と区別する。
    result = summarize_run([call(1100, strategy="timeout")], experiment(), 15, 1000)
    assert result["onset"] is None and result["recovery_s"] is None


def test_last_healthy_call_is_only_used_when_every_call_is_affected():
    # 一部の呼び出しだけに障害を起こす実験では、正常な表示が最後まで混ざる。
    calls = [call(1010, slow=True), call(1100), call(1150, slow=True)]
    assert summarize_run(calls, experiment(), 15, 1000, percentage=50)["onset"] == {"first_affected_s": 10}
