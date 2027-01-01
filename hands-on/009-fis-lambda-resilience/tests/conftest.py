# テストの共通の設定。AWS を呼ばないことを保証し、Lambda の関数のコードを import できるようにする。
import os
import sys
from pathlib import Path

# このファイルの 1 つ上（hands-on/009-fis-lambda-resilience/）を基準にする。
ROOT = Path(__file__).resolve().parents[1]
# fis_check パッケージと run_experiment.py を import できるようにする。
sys.path.insert(0, str(ROOT))
# Lambda の関数のコード（infra/lambda/）を import できるようにする。
sys.path.insert(0, str(ROOT / "infra" / "lambda"))

# 商品ページの関数は、読み込まれた時点で環境変数を読み、クライアントを作る。import の前にダミーの値を入れる。
os.environ["AWS_DEFAULT_REGION"] = "us-west-2"
os.environ["RECOMMEND_FUNCTION_NAME"] = "recommend-for-test"
os.environ["RECOMMEND_TIMEOUT_SECONDS"] = "0.5"

# テストから実際の認証情報を読めないようにする（誤って AWS を呼んでも失敗させる）。
# クライアントは import の時点で作られるため、フィクスチャではなく、ここで設定する。
for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN"):
    os.environ.pop(name, None)
os.environ["AWS_ACCESS_KEY_ID"] = "dummy-for-test"
os.environ["AWS_SECRET_ACCESS_KEY"] = "dummy-for-test"
# 設定ファイルの場所を、存在しないパスに向ける。
os.environ["AWS_SHARED_CREDENTIALS_FILE"] = "/nonexistent/credentials"
os.environ["AWS_CONFIG_FILE"] = "/nonexistent/config"
# 認証情報を、EC2 のメタデータから取りに行かせない。
os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
