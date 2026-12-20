import boto3
import pytest

_AWS_ENV = (
    "AWS_PROFILE",
    "AWS_REGION",
    "AWS_DEFAULT_REGION",
    "ERGO_MODEL_ID",
    "COMPARE_MODEL_IDS",
)


@pytest.fixture(autouse=True)
def no_aws(monkeypatch):
    """テストから AWS に到達しないようにする。

    boto3 のセッションを作った時点でテストを失敗させ、実行環境の環境変数の影響も外す。
    """

    def refuse(*args, **kwargs):
        raise AssertionError("テストの中で boto3.Session が作られました。AWS を呼ぶ経路を通っています。")

    monkeypatch.setattr(boto3, "Session", refuse)
    monkeypatch.setattr(boto3, "client", refuse)
    for name in _AWS_ENV:
        monkeypatch.delenv(name, raising=False)
