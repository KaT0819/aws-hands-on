"""Amazon Ergo を Converse API で 1 回呼ぶ最小の例。

使い方:
    AWS_PROFILE=hands-on AWS_REGION=us-east-1 python invoke_minimal.py "質問の文"

モデル ID は環境変数 ERGO_MODEL_ID で変えられる（既定は global.amazon.ergo-1.0）。
"""

from __future__ import annotations

import os
import sys

import boto3

MODEL_ID = os.environ.get("ERGO_MODEL_ID", "global.amazon.ergo-1.0")
PROMPT = sys.argv[1] if len(sys.argv) > 1 else "Amazon Bedrock の Converse API を 3 文で説明してください。"

# プロファイルとリージョンは AWS_PROFILE と AWS_REGION から boto3 が読み取る。
client = boto3.client("bedrock-runtime")

response = client.converse(
    modelId=MODEL_ID,
    messages=[{"role": "user", "content": [{"text": PROMPT}]}],
    # Ergo-1.0 は出力の上限の一部を推論に使うため、8,192 以上を指定する。
    inferenceConfig={"maxTokens": 8192},
)

# アシスタントのメッセージは、推論のブロックのあとに回答の text のブロックが続く。
for block in response["output"]["message"]["content"]:
    if "text" in block:
        print(block["text"])

usage = response["usage"]
print("---")
print(f"stopReason: {response['stopReason']}")
print(f"inputTokens: {usage['inputTokens']}, outputTokens: {usage['outputTokens']}")
print(f"latencyMs: {response['metrics']['latencyMs']}")
