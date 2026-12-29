# テストの共通の設定。AWS とモデルを呼ばないことを保証する。
import importlib.util
import sys
from pathlib import Path

import pytest

# このファイルの 1 つ上（hands-on/005-decision-models-agent-test/）を基準に、agent_test を import できるようにする。
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Lambda の関数のコード（infra/lambda/handler.py）を import できるようにする。
sys.path.insert(0, str(ROOT / "infra" / "lambda"))
# Lambda の zip の中と同じく、004 の関数のコードを insurance_tools という名前で読み込む。
spec = importlib.util.spec_from_file_location(
    "insurance_tools", ROOT.parent / "004-agentcore-temporal-policy" / "infra" / "lambda" / "handler.py")
sys.modules["insurance_tools"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys.modules["insurance_tools"])


@pytest.fixture(autouse=True)
def no_aws_credentials(monkeypatch):
    # テストから実際の認証情報を読めないようにする（誤って AWS を呼んでも失敗させる）。
    for name in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    # 設定ファイルの場所を、存在しないパスに向ける。
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/nonexistent/credentials")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/nonexistent/config")
