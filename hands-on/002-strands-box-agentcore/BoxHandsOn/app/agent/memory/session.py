# AgentCore Memory を使うセッション管理を作る。テンプレートの処理に日本語のコメントを足したもの。
import os
from typing import Optional

# Strands Agents と AgentCore Memory をつなぐ設定とセッション管理のクラス。
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig, RetrievalConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager

# Memory の ID。デプロイ先では Runtime の環境変数に設定される。実行する PC での実行（`agentcore dev`）では設定されない。
MEMORY_ID = os.getenv("MEMORY_AGENTMEMORY_ID")
# Memory を呼ぶリージョン。
REGION = os.getenv("AWS_REGION")

# セッション ID と利用者の ID から、セッション管理を返す。
def get_memory_session_manager(
        session_id: str, actor_id: str,
) -> Optional[AgentCoreMemorySessionManager]:
    # Memory の ID がない場合（実行する PC での実行）は、Memory を使わない。
    if not MEMORY_ID:
        return None

    # 長期の記憶の取り出し方。名前空間ごとに、取り出す件数（top_k）を決める。
    retrieval_config = {
        # 利用者ごとの事実（SEMANTIC の戦略）を 3 件まで。
        f"/users/{actor_id}/facts": RetrievalConfig(top_k=3, relevance_score=0.0),
        # セッションごとの出来事（EPISODIC の戦略）を 5 件まで。
        f"/episodes/{actor_id}/{session_id}": RetrievalConfig(top_k=5, relevance_score=0.0),
    }

    # Memory の呼び出しは、Gateway を通らずに AgentCore に直接届く。Box はこの通信もポリシーで判定する。
    return AgentCoreMemorySessionManager(
        AgentCoreMemoryConfig(
            memory_id=MEMORY_ID,
            session_id=session_id,
            actor_id=actor_id,
            retrieval_config=retrieval_config,
        ),
        REGION,
    )
