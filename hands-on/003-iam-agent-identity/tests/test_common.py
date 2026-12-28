"""boto3 のセッションを作る処理のテスト。AWS には到達しない。"""

import boto3
import pytest

import common


class _FakeSession:
    """boto3.Session の代わり。渡された引数を記録するだけで、AWS を呼ばない。"""

    def __init__(self, **kwargs):
        self.kwargs = kwargs


@pytest.fixture
def fake_session(monkeypatch):
    # conftest.py がふさいだ入口を、引数を記録する代わりの型に差し替える。
    monkeypatch.setattr(boto3, "Session", _FakeSession)


def test_session_gets_region_from_aws_region_alone(monkeypatch, fake_session):
    # boto3 は AWS_REGION を読まないため、値を region_name で渡す必要がある。
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    assert common.aws_session().kwargs == {"region_name": "us-west-2"}


def test_session_gets_region_from_aws_default_region(monkeypatch, fake_session):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert common.aws_session().kwargs == {"region_name": "us-east-1"}


def test_session_prefers_aws_region_when_both_differ(monkeypatch, fake_session):
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-northeast-1")
    assert common.aws_session().kwargs == {"region_name": "us-west-2"}


def test_session_is_not_created_without_region(fake_session):
    # リージョンが決まらないときは、セッションを作らずに止める。
    with pytest.raises(SystemExit) as stopped:
        common.aws_session()
    assert "AWS_REGION" in str(stopped.value)


def test_load_settings_exits_with_terraform_stderr(monkeypatch):
    import subprocess

    def fake_run(command, **kwargs):
        # terraform output が、初期化の前に実行されて失敗した場合。
        raise subprocess.CalledProcessError(1, command, output="", stderr="Error: Required plugins are not installed\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    # traceback ではなく、Terraform のエラー文を表示して終了する。
    with pytest.raises(SystemExit) as stopped:
        common.load_settings()
    assert "Error: Required plugins are not installed" in str(stopped.value)
