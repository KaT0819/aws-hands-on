# テストの共通の設定。AWS を呼ばないことを保証し、Lambda の関数のコードを import できるようにする。
import os
import sys
from pathlib import Path

import pytest

# このファイルの 1 つ上（hands-on/006-cloudfront-functions-fetch/）を基準にする。
ROOT = Path(__file__).resolve().parents[1]
# report_gate パッケージを import できるようにする。
sys.path.insert(0, str(ROOT))
# Lambda の関数のコード（infra/lambda/handler.py）を import できるようにする。
sys.path.insert(0, str(ROOT / "infra" / "lambda"))

# Lambda の実行環境にある環境変数。import のときに読まれるため、ここで決めた値にする。
os.environ["AWS_REGION"] = "us-west-2"
os.environ["TABLE_NAME"] = "contracts-test"


@pytest.fixture(autouse=True)
def no_aws_credentials(monkeypatch):
    # テストから実際の認証情報を読めないようにする（誤って AWS を呼んでも失敗させる）。
    for name in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    # 設定ファイルの場所を、存在しないパスに向ける。
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/nonexistent/credentials")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/nonexistent/config")
