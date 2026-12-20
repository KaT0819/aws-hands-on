# テストから、エージェントのコード（BoxHandsOn/app/agent/）を import できるようにする。
import sys
from pathlib import Path

# このファイルの 2 つ上（hands-on/002-strands-box-agentcore/）を基準に、エージェントのディレクトリを求める。
AGENT_DIR = Path(__file__).resolve().parents[1] / "BoxHandsOn" / "app" / "agent"
# import の探索の先頭に足す。parse.py は標準ライブラリだけを使うため、依存の導入はいらない。
sys.path.insert(0, str(AGENT_DIR))
