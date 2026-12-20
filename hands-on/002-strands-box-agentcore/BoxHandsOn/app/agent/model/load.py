# Strands Agents の、Amazon Bedrock を呼ぶモデルのクラス。
from strands.models.bedrock import BedrockModel

# 使うモデルの ID。雛形の既定は `global.anthropic.claude-sonnet-5-5`（クロスリージョン推論のプロファイル）。
# このハンズオンでは、us-west-2 のリージョン内推論で呼べる DeepSeek V3.2 に差し替えている。
# AgentCore Runtime では、Box の Gateway が呼べるモデルは `agentcore/agentcore.json` の `modelId` の
# 1 つだけになる。ここを変える場合は、`modelId` も同じ値に変えて、デプロイし直す。
MODEL_ID = "deepseek.v3.2"


def load_model() -> BedrockModel:
    """Get Bedrock model client using IAM credentials."""
    # 認証情報はコードに書かない。Box の外側（手元ではプロキシ、Runtime では Gateway）が署名する。
    return BedrockModel(model_id=MODEL_ID)
