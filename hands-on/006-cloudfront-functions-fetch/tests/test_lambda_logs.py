# Lambda の REPORT の行の読み取りのテスト。
from report_gate.lambda_logs import parse_report

COLD = (
    "REPORT RequestId: 00000000-0000-0000-0000-000000000000\tDuration: 210.55 ms\tBilled Duration: 611 ms\t"
    "Memory Size: 128 MB\tMax Memory Used: 80 MB\tInit Duration: 400.12 ms\t"
)
WARM = "REPORT RequestId: 00000000-0000-0000-0000-000000000000\tDuration: 5.10 ms\tBilled Duration: 6 ms\tMemory Size: 128 MB\tMax Memory Used: 80 MB\t"


def test_parse_cold_and_warm():
    assert parse_report(COLD) == {"duration": 210.55, "init": 400.12, "memory": 80}
    assert parse_report(WARM) == {"duration": 5.10, "init": None, "memory": 80}


def test_other_lines_are_ignored():
    assert parse_report("START RequestId: x Version: $LATEST") is None
