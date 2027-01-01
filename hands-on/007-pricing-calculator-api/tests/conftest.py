# 試験の共通の設定。AWS を呼ばないことを保証し、見本の計画と使用量を読めるようにする。
import json
import sys
import tomllib
from decimal import Decimal
from pathlib import Path

import pytest

# このファイルの 1 つ上（hands-on/007-pricing-calculator-api/）を基準にする。
ROOT = Path(__file__).resolve().parents[1]
# cost_gate パッケージと、直下のスクリプトを import できるようにする。
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def no_aws_credentials(monkeypatch):
    # 試験から実際の認証情報を読めないようにする（誤って AWS を呼んでも失敗させる）。
    for name in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    # 設定ファイルの場所を、存在しないパスに向ける。
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/nonexistent/credentials")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/nonexistent/config")


@pytest.fixture
def load_plan():
    # 見本の Terraform から作った計画の JSON を、必要な項目だけに絞ったもの。
    def load(name):
        return json.loads((ROOT / "tests" / "fixtures" / f"plan-{name}.json").read_text())

    return load


@pytest.fixture
def usage():
    # 手順で使う使用量のファイルを、そのまま試験にも使う。
    with open(ROOT / "usage.toml", "rb") as file:
        return tomllib.load(file, parse_float=Decimal)
