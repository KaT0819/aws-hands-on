# 上限と、計算できなかった項目による判定の試験。
from decimal import Decimal

from cost_gate.judge import judge
from cost_gate.mapping import Problem

LIMIT = Decimal(10)


def test_passes_up_to_the_limit():
    assert judge(Decimal("10"), LIMIT, []) == []


def test_stops_over_the_limit():
    reasons = judge(Decimal("10.01"), LIMIT, [])
    assert len(reasons) == 1 and "10.01" in reasons[0]


def test_stops_when_something_is_uncounted_even_if_the_total_is_low():
    # 合計が上限より低くても、計算できなかった項目があれば通さない。
    reasons = judge(Decimal("1"), LIMIT, [Problem("aws_kinesis_stream.events[0]", "対応表にない")])
    assert len(reasons) == 1 and "計算できない項目" in reasons[0]


def test_reports_both_reasons():
    assert len(judge(Decimal("11"), LIMIT, [Problem("a", "b")])) == 2
