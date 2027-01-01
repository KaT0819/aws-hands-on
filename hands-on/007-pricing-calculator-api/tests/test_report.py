# 結果の表の試験。日本語の幅をそろえ、計算できなかった項目の名前を出す。
from decimal import Decimal

from cost_gate.mapping import Problem, UsageLine
from cost_gate.report import pad, render, width


def test_width_counts_japanese_as_two_columns():
    assert width("NAT の時間") == 10
    assert width(pad("NAT の時間", 12)) == 12


def test_report_shows_rows_in_descending_cost_and_problem_names():
    def line(label, source):
        return UsageLine((source,), label, "AmazonEC2", "u", "", "Hrs", Decimal(730))

    text = render(
        [(line("安い項目", "aws_eip.a"), Decimal("3.65")), (line("高い項目", "aws_nat_gateway.a"), Decimal("32.85"))],
        [("aws_vpc.main", "VPC")],
        [Problem("aws_kinesis_stream.a", "対応表にない")],
        Decimal("36.5"),
        Decimal(10),
        ["上限を超えた"],
    )
    # 高い項目を先に出す。
    assert text.index("高い項目") < text.index("安い項目")
    assert "aws_kinesis_stream.a" in text
    assert "36.50 USD" in text


def test_tiny_cost_is_not_shown_as_zero():
    # 0.005 USD 未満の費用を「0.00」と出すと、無料と区別できない。
    line = UsageLine(("aws_lambda_function.a",), "リクエスト", "AWSLambda", "u", "", "Requests", Decimal(10000))
    assert "0.002" in render([(line, Decimal("0.002"))], [], [], Decimal("0.002"), Decimal(10), [])
