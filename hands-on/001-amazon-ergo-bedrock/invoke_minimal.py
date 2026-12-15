"""Amazon Ergo を Converse API で 1 回呼ぶ最小の例。

使い方:
    AWS_PROFILE=hands-on AWS_REGION=us-west-2 python invoke_minimal.py "質問の文"

モデル ID は環境変数 ERGO_MODEL_ID で変えられる（既定は global.amazon.ergo-1.0）。

参考:
    モデルカード
    https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html
    Converse API
    https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
"""

# 型の注釈を文字列として扱う（古い Python でも新しい書き方の注釈を使えるようにする）。
from __future__ import annotations

# 環境変数を読むために使う。
import os
# コマンドラインの引数を読むために使う。
import sys

# AWS の SDK。認証情報の読み取りと、API の呼び出しを受け持つ。
import boto3

# --- 1. 呼び出すモデルを決める ---------------------------------------------
# Amazon Ergo-1.0 は、クロスリージョン推論だけに対応している。
# そのため、基のモデル ID（amazon.ergo-1.0）ではなく、推論プロファイルの ID を指定する。
#   global.amazon.ergo-1.0 : モデルが有効な任意のリージョンに振り分ける（料金が低い側）
#   us.amazon.ergo-1.0     : 米国の 4 リージョンの間だけで振り分ける
# データを置く場所に制約がある場合は、us のプロファイルを ERGO_MODEL_ID で指定する。
# https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0-coding-tools.html
# 環境変数 ERGO_MODEL_ID があればその値を、なければグローバルのプロファイルを使う。
MODEL_ID = os.environ.get("ERGO_MODEL_ID", "global.amazon.ergo-1.0")

# 質問の文は 1 つ目の引数で受け取る。引数がない場合は、既定の文を使う。
PROMPT = sys.argv[1] if len(sys.argv) > 1 else "Amazon Bedrock の Converse API を 3 文で説明してください。"

# --- 2. クライアントを作る -------------------------------------------------
# モデルの呼び出しに使うサービス名は "bedrock-runtime"。
# （"bedrock" は、モデルの一覧の取得などの管理用の API）
# プロファイルは、環境変数 AWS_PROFILE から boto3 が読み取る。
# リージョンは引数で渡す。boto3 がリージョンとして読み取る環境変数は AWS_DEFAULT_REGION で、
# AWS CLI が読み取る AWS_REGION は読み取らないため、渡さない場合はプロファイルの既定のリージョンから呼ぶ。
# AWS_REGION がない場合は None になり、boto3 の既定の解決（AWS_DEFAULT_REGION、プロファイルの設定）を使う。
# https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html
client = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION") or None)

# --- 3. Converse API を呼ぶ ------------------------------------------------
# Converse API は、モデルごとの違いを吸収した共通の形式で、会話を送る API。
# 同じコードのまま modelId を変えると、ほかのモデルを呼べる（比較スクリプトはこの性質を使う）。
response = client.converse(
    # モデル ID、または推論プロファイルの ID。
    modelId=MODEL_ID,
    # 会話の履歴。role は "user" か "assistant"。content はブロックの配列で、ここでは text を 1 つ渡す。
    messages=[{"role": "user", "content": [{"text": PROMPT}]}],
    # maxTokens は、出力トークンの上限。
    # Ergo-1.0 は常に推論（reasoning）を行い、その分も出力トークンとして数える。
    # 上限が小さいと、推論だけで上限に達して回答が出ないため、公式ドキュメントは 8,192 以上を案内している。
    # 出力トークンは課金の対象（グローバルで 100 万トークンあたり 3.00 USD）なので、
    # この値が 1 回の呼び出しの出力の費用の上限になる（8,192 トークンで約 0.025 USD）。
    inferenceConfig={"maxTokens": 8192},
)

# --- 4. 回答を取り出す -----------------------------------------------------
# 応答の本体は response["output"]["message"]["content"] のブロックの配列。
# Ergo-1.0 では、推論のブロック（reasoningContent）のあとに回答のブロック（text）が続く。
# 先頭の要素を取り出すと推論のブロックになるため、ブロックを順に調べる。
for block in response["output"]["message"]["content"]:
    # text のキーを持つブロックだけが回答。
    if "text" in block:
        # 回答を表示する。
        print(block["text"])

# --- 5. 呼び出しの記録を表示する -------------------------------------------
# usage は、課金の基になるトークン数。outputTokens は推論の分を含む。
usage = response["usage"]
# 回答と記録の区切りを表示する。
print("---")
# stopReason は、生成が止まった理由。end_turn は通常の終了、max_tokens は上限に達した終了。
print(f"stopReason: {response['stopReason']}")
# 入力と出力のトークン数。料金表の値を掛けると費用を見積もれる。
print(f"inputTokens: {usage['inputTokens']}, outputTokens: {usage['outputTokens']}")
# latencyMs は、サービス側で測った処理時間（ミリ秒）。ネットワークの往復を含まない。
print(f"latencyMs: {response['metrics']['latencyMs']}")
