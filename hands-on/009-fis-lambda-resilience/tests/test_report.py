# 端末に出す表のテスト。
from fis_check.report import comparison_table, pad, width


def test_width_counts_japanese_as_two():
    assert width("abc") == 3
    assert width("対策なし") == 8
    assert pad("対策", 6) == "対策  "


def test_comparison_table_shows_rates_with_counts():
    rows = {
        "none": {"count": 10, "ok": 0, "shown": 0, "ok_rate": 0.0, "p50_ms": 2105.4, "p95_ms": 2210.0, "attempts_per_page": 1.0},
        "fallback": {"count": 8, "ok": 8, "shown": 0, "ok_rate": 100.0, "p50_ms": 1810.0, "p95_ms": 1850.0, "attempts_per_page": 3.0},
        "retry": {"count": 0},
    }
    lines = comparison_table(rows).splitlines()
    assert "0.0%（0/10）" in lines[1] and "2,105 ms" in lines[1] and "2,210 ms" in lines[1]
    assert "100.0%（8/8）" in lines[2] and "3.0 回" in lines[2]
    # ページは開けても、おすすめは出ていないことがわかる。
    assert lines[2].count("100.0%") == 1 and " 0.0%" in lines[2]
    # 測っていない備えの行は出さない。
    assert len(lines) == 3
    # 列の位置がそろっている。
    assert len({width(line) for line in lines}) == 1
