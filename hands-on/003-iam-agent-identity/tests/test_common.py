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
