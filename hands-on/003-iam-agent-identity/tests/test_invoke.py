"""invoke.py の表示と終了コードのテスト。AWS には到達しない。"""

import sys
from types import SimpleNamespace

import pytest

import invoke

RUNTIMES = ["agent_a", "agent_b"]


def _result(allowed, error_code=None):
    return {"caller": "arn:aws:sts::123456789012:assumed-role/r/s", "allowed": allowed, "body": "hello" if allowed else None, "error_code": error_code, "error_message": None if allowed else "failed"}


def _run(monkeypatch, capsys, responses):
    """AWS を呼ぶ部分を差し替えて main() を実行し、終了コードと表示を返す。"""
    # 設定は、バケットポリシーあり（A の ID 付きだけ許可）とする。
    monkeypatch.setattr(invoke, "load_settings", lambda: SimpleNamespace(runtime_names=RUNTIMES, restricted=True))
    # セッションとクライアントは使われないため、中身のない代わりを渡す。
    monkeypatch.setattr(invoke, "aws_session", lambda: SimpleNamespace(client=lambda name: object()))
    monkeypatch.setattr(invoke, "find_runtime", lambda control, name: {"agentRuntimeArn": f"arn:aws:bedrock-agentcore:us-west-2:123456789012:runtime/{name}-x"})
    # Runtime の呼び出しは、用意した応答を返す。
    monkeypatch.setattr(invoke, "invoke", lambda data, arn, name, attempts: responses[name])
    monkeypatch.setattr(sys, "argv", ["invoke.py"])
    code = invoke.main()
    return code, capsys.readouterr().out


def test_exit_code_is_zero_when_denied_rows_are_access_denied(monkeypatch, capsys):
    responses = {
        "agent_a": {"with_identity": _result(True), "without_identity": _result(False, "AccessDenied")},
        "agent_b": {"with_identity": _result(False, "AccessDenied"), "without_identity": _result(False, "AccessDenied")},
    }
    code, out = _run(monkeypatch, capsys, responses)
    assert code == 0
    assert "すべて期待どおり。" in out


@pytest.mark.parametrize("error_code", ["ExpiredToken", "EndpointConnectionError", "NoCredentialsError"])
def test_exit_code_is_one_when_a_denied_row_failed_for_another_reason(monkeypatch, capsys, error_code):
    responses = {
        "agent_a": {"with_identity": _result(True), "without_identity": _result(False, "AccessDenied")},
        "agent_b": {"with_identity": _result(False, error_code), "without_identity": _result(False, "AccessDenied")},
    }
    code, out = _run(monkeypatch, capsys, responses)
    assert code == 1
    assert "すべて期待どおり。" not in out
    assert f"agent_b / ID 付き: 期待は 拒否（AccessDenied）、結果は エラー（{error_code}）" in out
