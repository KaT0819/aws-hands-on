# 見積もりのコマンド全体の試験。API だけを差し替え、終了コードと表示を確かめる。
import json

import pytest
from botocore.exceptions import ClientError
from conftest import ROOT

import estimate_plan
from test_estimate import FakeApi

# 料金表で確かめたオレゴンの単価。
PRICES = {
    "USW2-Request-ARM": [(0, 0.0000002)], "USW2-Lambda-GB-Second-ARM": [(0, 0.0000133334)],
    "USW2-ReadRequestUnits": [(0, 0.000000125)], "USW2-WriteRequestUnits": [(0, 0.000000625)],
    "USW2-TimedStorage-ByteHrs": [(0, 0.023)], "USW2-Requests-Tier1": [(0, 0.000005)],
    "USW2-Requests-Tier2": [(0, 0.0000004)], "USW2-DataProcessing-Bytes": [(0, 0.5)],
    "USW2-DataTransfer-Out-Bytes": [(0, 0.09)], "USW2-NatGateway-Hours": [(0, 0.045)],
    "USW2-NatGateway-Bytes": [(0, 0.045)], "USW2-PublicIPv4:InUseAddress": [(0, 0.005)],
    "USW2-InstanceUsage:db.t4g.micro": [(0, 0.016)], "USW2-RDS:GP3-Storage": [(0, 0.115)],
    "USW2-RDS:ChargedBackupUsage": [(0, 0.095)], "USW2-AWSSecretsManager-Secrets": [(0, 0.4)],
}
UNITS = {
    "USW2-Request-ARM": "Requests", "USW2-Lambda-GB-Second-ARM": "Lambda-GB-Second",
    "USW2-ReadRequestUnits": "ReadRequestUnits", "USW2-WriteRequestUnits": "WriteRequestUnits",
    "USW2-TimedStorage-ByteHrs": "GB-Mo", "USW2-Requests-Tier1": "Requests", "USW2-Requests-Tier2": "Requests",
    "USW2-DataProcessing-Bytes": "GB", "USW2-DataTransfer-Out-Bytes": "GB", "USW2-NatGateway-Hours": "Hrs",
    "USW2-NatGateway-Bytes": "GB", "USW2-PublicIPv4:InUseAddress": "Hrs", "USW2-InstanceUsage:db.t4g.micro": "Hrs",
    "USW2-RDS:GP3-Storage": "GB-Mo", "USW2-RDS:ChargedBackupUsage": "GB-Mo", "USW2-AWSSecretsManager-Secrets": "Secrets",
}


def run(monkeypatch, plan, api=None, limit="10"):
    # API のクライアントだけを差し替えて、コマンドと同じ入り口から実行する。
    monkeypatch.setattr(estimate_plan, "make_client", lambda: api or FakeApi(PRICES, UNITS))
    path = ROOT / "tests" / "fixtures" / f"plan-{plan}.json" if isinstance(plan, str) else plan
    return estimate_plan.main(["--plan", str(path), "--usage", str(ROOT / "usage.toml"), "--limit", limit])


def test_base_plan_passes(monkeypatch, capsys):
    assert run(monkeypatch, "base") == 0
    assert "判定: 通過" in capsys.readouterr().out


def test_over_limit_plan_stops_and_shows_the_cause(monkeypatch, capsys):
    assert run(monkeypatch, "over-limit") == 1
    out = capsys.readouterr().out
    assert "判定: 停止" in out
    # どの項目がいくらかを、表で読める。
    assert "aws_nat_gateway.main[0]" in out and "32.85" in out


def test_unsupported_resource_stops_even_under_the_limit(monkeypatch, capsys):
    assert run(monkeypatch, "unsupported") == 1
    assert "aws_kinesis_stream.events[0]" in capsys.readouterr().out


def test_log_group_left_behind_stops_even_under_the_limit(monkeypatch, capsys, tmp_path, load_plan):
    # skip_destroy = true のロググループを消す変更。計画では削除になるが、ログの保存の料金は残る。
    plan = load_plan("base")
    plan["resource_changes"].append({
        "address": "aws_cloudwatch_log_group.old", "mode": "managed", "type": "aws_cloudwatch_log_group",
        "change": {"actions": ["delete"], "before": {"skip_destroy": True}, "after": None, "after_unknown": {}},
    })
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    assert run(monkeypatch, path) == 1
    out = capsys.readouterr().out
    assert "判定: 停止" in out and "aws_cloudwatch_log_group.old" in out


def test_api_failure_is_not_a_pass(monkeypatch, capsys):
    class Denied:
        def get_usage_lines_estimated_cost(self, **kwargs):
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "GetUsageLinesEstimatedCost")

    # 見積もりができなかったときは、上限を超えた場合（1）と区別できる終了コードを返す。
    assert run(monkeypatch, "base", Denied()) == 2
    assert "AccessDeniedException" in capsys.readouterr().err


def test_partial_plan_is_not_a_pass(monkeypatch, capsys, tmp_path, load_plan):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(load_plan("base") | {"complete": False}))
    assert run(monkeypatch, path) == 2


@pytest.mark.parametrize("limit", ["-1", "NaN", "abc"])
def test_broken_limit_is_rejected(monkeypatch, limit):
    with pytest.raises(SystemExit):
        run(monkeypatch, "base", limit=limit)
