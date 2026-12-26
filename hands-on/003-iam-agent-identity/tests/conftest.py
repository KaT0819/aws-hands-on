"""テストの共通の設定。テストから AWS に到達しないようにする。"""

import boto3
import pytest

# 実行環境の設定がテストの結果に影響しないように、外す環境変数。
_AWS_ENV = ("AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION")


@pytest.fixture(autouse=True)
def no_aws(monkeypatch):
    """boto3 のセッションやクライアントを作った時点で、テストを失敗させる。"""

    def refuse(*args, **kwargs):
        raise AssertionError("テストの中で boto3 のクライアントが作られました。AWS を呼ぶ経路を通っています。")

    # セッションとクライアントの両方の入口をふさぐ。
    monkeypatch.setattr(boto3, "Session", refuse)
    monkeypatch.setattr(boto3, "client", refuse)
    # プロファイルとリージョンの環境変数を外す。
    for name in _AWS_ENV:
        monkeypatch.delenv(name, raising=False)
