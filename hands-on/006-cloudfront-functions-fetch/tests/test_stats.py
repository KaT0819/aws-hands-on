# 測定の集計のテスト。
import pytest

from report_gate.stats import pad, percentile, summarize


def test_percentile_uses_nearest_rank():
    values = list(range(1, 101))
    assert percentile(values, 95) == 95
    assert percentile([5], 95) == 5
    assert percentile([3, 1, 2], 50) == 2


def test_percentile_rejects_empty():
    with pytest.raises(ValueError):
        percentile([], 50)


def test_summarize():
    s = summarize([10.0, 30.0, 20.0, 40.0])
    assert s == {"count": 4, "median": 25.0, "p95": 40.0, "min": 10.0, "max": 40.0}


def test_pad_counts_full_width_as_two():
    assert pad("確認なし", 10) == "確認なし  "
    assert pad("KVS", 5) == "KVS  "
    assert pad("12.3 ms", 9, right=True) == "  12.3 ms"
