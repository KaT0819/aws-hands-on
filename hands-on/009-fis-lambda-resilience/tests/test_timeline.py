# 障害が効き始めるまでと、消えるまでの時間の計算のテスト。
from fis_check.calls import Call
from fis_check.timeline import between, is_affected, onset, recovery


def at(t, affected, ok=True):
    # 影響を受けた呼び出しは、2,100 ミリ秒かかる（または失敗する）。
    return Call("none", float(t), ok, ok, 2100.0 if affected else 110.0, 0.0, ("ok",) if ok else ("error",))


def test_affected_means_slow_or_failed():
    assert is_affected(at(0, True), slow_ms=1000)
    assert is_affected(at(0, False, ok=False), slow_ms=1000)
    assert not is_affected(at(0, False), slow_ms=1000)


def test_onset_measures_first_effect_and_last_healthy_call():
    # アクションの開始は 100 秒。一部の実行環境から効き始め、130 秒のあとはすべてが遅い。
    calls = [at(90, False), at(105, False), at(110, True), at(130, False), at(131, True), at(150, True), at(210, False)]
    assert onset(calls, action_start=100, action_end=200, slow_ms=1000) == {"first_affected_s": 10, "last_healthy_s": 30}


def test_onset_ignores_the_recovery_before_the_end():
    # 障害は、アクションの終わりの時刻より少し早く消えることがある。回復したあとの表示は、効き始めに数えない。
    calls = [at(105, False), at(110, True), at(190, True), at(199, False)]
    assert onset(calls, 100, 200, 1000) == {"first_affected_s": 10, "last_healthy_s": 5}


def test_onset_without_any_effect():
    assert onset([at(105, False)], 100, 200, 1000) == {"first_affected_s": None, "last_healthy_s": None}


def test_recovery_is_the_last_affected_call_after_the_end():
    calls = [at(195, True), at(205, True), at(212, True), at(213, False), at(220, False)]
    assert recovery(calls, action_end=200, slow_ms=1000) == 12


def test_recovery_without_any_effect_after_the_end():
    assert recovery([at(205, False)], 200, 1000) == 0


def test_between_includes_the_start_and_excludes_the_end():
    calls = [at(99, False), at(100, False), at(199, False), at(200, False)]
    assert [c.started_at for c in between(calls, 100, 200)] == [100, 199]
