"""`terraform output -json` の結果から、スクリプトの設定を作る処理のテスト。"""

import json
import subprocess

import pytest

from agent_identity import settings


def _outputs(**overrides):
    """terraform output -json と同じ形（各値が value を持つ）の辞書を作る。"""
    values = {
        "bucket_name": "hands-on-003-agent-identity-abc",
        "object_key": "report.txt",
        "ecr_repository_url": "111122223333.dkr.ecr.us-west-2.amazonaws.com/hands-on-003-agent-identity",
        "image_tag": "v1",
        "execution_role_arn": "arn:aws:iam::111122223333:role/hands-on-003-agent-execution",
        "provider_name": "p",
        "template_name": "t",
        "runtime_names": ["agent_a", "agent_b"],
        "restrict_to_agent_a": True,
    }
    values.update(overrides)
    return {key: {"value": value} for key, value in values.items()}


def test_settings_are_built_from_outputs():
    result = settings.from_outputs(_outputs())
    assert result.bucket_name == "hands-on-003-agent-identity-abc"
    assert result.object_key == "report.txt"
    assert result.image_uri == "111122223333.dkr.ecr.us-west-2.amazonaws.com/hands-on-003-agent-identity:v1"
    assert result.execution_role_arn.endswith(":role/hands-on-003-agent-execution")
    assert result.provider_name == "p"
    assert result.template_name == "t"
    assert result.runtime_names == ["agent_a", "agent_b"]
    assert result.restricted is True


def test_account_id_is_taken_from_role_arn():
    assert settings.from_outputs(_outputs()).account_id == "111122223333"


def test_missing_output_is_reported_by_name():
    outputs = _outputs()
    del outputs["bucket_name"]
    with pytest.raises(ValueError, match="bucket_name"):
        settings.from_outputs(outputs)


def test_empty_outputs_mean_terraform_apply_has_not_run():
    with pytest.raises(ValueError, match="terraform apply"):
        settings.from_outputs({})


def test_runtime_names_are_validated():
    with pytest.raises(ValueError):
        settings.from_outputs(_outputs(runtime_names=["agent-a", "agent_b"]))


def test_load_runs_terraform_output_in_infra_dir(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, **kwargs):
        # 実行されるコマンドを記録し、terraform の出力の代わりを返す。
        seen["command"] = command
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(_outputs()), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = settings.load(tmp_path)
    assert seen["command"] == ["terraform", f"-chdir={tmp_path}", "output", "-json"]
    assert result.provider_name == "p"


def _fail_with(stderr):
    """terraform output が失敗した場合の代わり。終了コード 1 と、渡された標準エラーを持つ例外を出す。"""

    def fake_run(command, **kwargs):
        raise subprocess.CalledProcessError(1, command, output="", stderr=stderr)

    return fake_run


def test_load_reports_terraform_stderr_when_command_fails(monkeypatch, tmp_path):
    # terraform init の前に実行した場合の、Terraform のエラー文。
    stderr = "Error: Required plugins are not installed\n\nRun terraform init\n"
    monkeypatch.setattr(subprocess, "run", _fail_with(stderr))
    with pytest.raises(ValueError) as raised:
        settings.load(tmp_path)
    # Terraform のエラー文が、そのまま（前後の空白だけを除いて）入っている。
    assert stderr.strip() in str(raised.value)
    # どのコマンドが失敗したかも入っている。
    assert "terraform output" in str(raised.value)
