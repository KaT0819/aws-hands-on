"""AgentCore Runtime で動かすエージェント。モデルは呼ばず、S3 のオブジェクトを 2 種類の認証情報で読む。

- ID なし: bedrock_agentcore を import する前に作ったクライアント。実行ロールの認証情報だけで署名する。
- ID 付き: import のあとに作ったクライアント。AgentCore SDK が取得した、エージェントの ID の付いた認証情報で署名する。
"""

# 環境変数と Python の版を読むために使う。
import os
import platform

# AWS SDK。
import boto3

# --- ここから: ID の付かない認証情報のクライアント -------------------------------
# bedrock_agentcore を import する前にクライアントを作る。
# boto3 は、クライアントを作る時点で認証情報を決める。この時点では SDK の仕組みが入っていないため、
# 実行ロールの認証情報（ID なし）を持ったままになる。プレビューの制限の確認に使う。
PLAIN_S3 = boto3.client("s3")
PLAIN_STS = boto3.client("sts")
# --- ここまで -------------------------------------------------------------------

# AgentCore SDK。import した時点で、boto3 の認証情報の解決の順に、ID 付きの認証情報が加わる。
from bedrock_agentcore import BedrockAgentCoreApp  # noqa: E402

# S3 を読んで結果をまとめる処理（このディレクトリの s3_check.py）。
from s3_check import check  # noqa: E402

# 読む対象。Runtime の作成時に、環境変数で渡す。
BUCKET_NAME = os.environ["BUCKET_NAME"]
OBJECT_KEY = os.environ["OBJECT_KEY"]

# /invocations と /ping を持つ HTTP サーバー（ポート 8080）を用意する。
app = BedrockAgentCoreApp()


@app.entrypoint
def handler(payload, context):
    """呼び出し 1 回ごとに実行される。payload の中身は使わない。"""
    # import のあと、呼び出しの中でクライアントを作る。エージェントの ID の付いた認証情報で署名される。
    identity_s3 = boto3.client("s3")
    identity_sts = boto3.client("sts")
    return {
        # コンテナの Python の版。
        "python": platform.python_version(),
        # 読んだ対象。
        "object": f"s3://{BUCKET_NAME}/{OBJECT_KEY}",
        # ID 付きの認証情報での結果。
        "with_identity": check(identity_s3, identity_sts, BUCKET_NAME, OBJECT_KEY),
        # ID なしの認証情報での結果。
        "without_identity": check(PLAIN_S3, PLAIN_STS, BUCKET_NAME, OBJECT_KEY),
    }


if __name__ == "__main__":
    # サーバーを起動する。
    app.run()
