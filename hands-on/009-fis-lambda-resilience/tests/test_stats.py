# 成功の割合と、表示の時間の集計のテスト。
import pytest

from fis_check.calls import Call
from fis_check.stats import percentile, summarize


def call(ok=True, duration=100.0, shown=True, strategy="none", results=("ok",)):
    return Call(strategy, 0.0, ok, shown, duration, duration + 150, results)


def test_percentile_is_a_measured_value():
    # 補間した値ではなく、実際に測った値を返す（nearest-rank）。
    values = list(range(1, 21))
    assert percentile(values, 50) == 10
    assert percentile(values, 95) == 19
    assert percentile([7], 95) == 7


def test_percentile_of_nothing_is_an_error():
    with pytest.raises(ValueError):
        percentile([], 50)


def test_summarize_counts_and_times():
    calls = [call(duration=100), call(duration=200), call(ok=False, shown=False, duration=300, results=("error",)), call(shown=False, duration=400, results=("error", "error", "error"))]
    s = summarize(calls)
    assert (s["count"], s["ok"], s["shown"]) == (4, 3, 2)
    assert s["ok_rate"] == 75.0
    assert (s["p50_ms"], s["p95_ms"]) == (200, 400)
    # おすすめの関数を呼んだ回数の平均。再試行で呼び出しが何倍になったかを見る。
    assert s["attempts_per_page"] == 1.5


def test_summarize_rejects_throttled_calls():
    # スロットリングが起きた回は、結果に混ぜない。
    with pytest.raises(ValueError, match="スロットリング"):
        summarize([call(results=("throttled",))])


def test_summarize_of_nothing():
    assert summarize([]) == {"count": 0}
