import json

import compare
from ergo_bench.pricing import load_price_table
from ergo_bench.metrics import RunRecord
from ergo_bench.pricing import Usage


def test_dry_run_prints_plan_and_does_not_need_aws(capsys):
    code = compare.main(["--dry-run", "--models", "qwen.qwen3-coder-next,unknown.model", "--runs", "2"])
    out = capsys.readouterr().out
    assert code == 0
    assert "global.amazon.ergo-1.0, qwen.qwen3-coder-next, unknown.model" in out
    assert "実行の数（モデル × 課題 × 回数）: 18" in out
    assert "unknown.model の料金が pricing.json にない" in out


def test_invalid_task_id_returns_usage_error(capsys):
    assert compare.main(["--dry-run", "--tasks", "nope"]) == 2
    assert "nope" in capsys.readouterr().err


def test_bundled_price_table_is_valid_and_has_ergo_profiles():
    table = load_price_table(compare.HERE / "pricing.json")
    assert {"global.amazon.ergo-1.0", "us.amazon.ergo-1.0"} <= set(table)


def test_write_results_redacts_raw_records(tmp_path):
    account = "9" * 12
    record = RunRecord(
        model_id="m1", task_id="qa", ok=False, elapsed_seconds=0.000244140625, usage=Usage(0, 0),
        turns=0, stop_reason=None, output_text="", error_code="AccessDeniedException",
        error_message=f"arn:aws:iam::{account}:user/x is not authorized",
    )
    compare.write_results(tmp_path, [record], "# 比較の結果\n")
    raw = (tmp_path / "raw" / "records.json").read_text(encoding="utf-8")
    assert account not in raw
    assert json.loads(raw)[0]["error_code"] == "AccessDeniedException"
    assert json.loads(raw)[0]["elapsed_seconds"] == 0.000244140625
    assert (tmp_path / "report.md").read_text(encoding="utf-8") == "# 比較の結果\n"


def test_run_is_refused_when_output_cost_upper_bound_exceeds_limit(capsys):
    code = compare.main(["--runs", "50", "--max-cost-usd", "1"])
    assert code == 2
    assert "上限" in capsys.readouterr().err


def test_run_is_refused_when_price_is_unknown(capsys):
    assert compare.main(["--models", "unknown.model"]) == 2
    assert "unknown.model" in capsys.readouterr().err


def test_dry_run_shows_output_cost_upper_bound(capsys):
    assert compare.main(["--dry-run"]) == 0
    # global.amazon.ergo-1.0: 8192 トークン × 8 回 × 3.00 USD / 100 万トークン
    assert "0.1966 USD" in capsys.readouterr().out


def test_guard_refuses_boto3_session_inside_tests():
    import boto3
    import pytest

    with pytest.raises(AssertionError):
        boto3.Session()


def test_full_run_with_injected_client_writes_report_without_aws(tmp_path, capsys):
    class FakeMeta:
        region_name = "us-east-1"

    class FakeClient:
        meta = FakeMeta()

        def converse(self, **kwargs):
            return {
                "output": {"message": {"role": "assistant", "content": [{"text": "合計は 760 円、みかんが不足"}]}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 10, "outputTokens": 20},
            }

    code = compare.main(["--out-dir", str(tmp_path)], client_factory=lambda config: FakeClient())
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert code == 0
    assert "- 呼び出し元のリージョン: us-east-1" in report
    assert report.count("`global.amazon.ergo-1.0` |") == 3
    assert (tmp_path / "raw" / "records.json").exists()
