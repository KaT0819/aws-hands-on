# このファイルは `agentcore create --template agent-python-strands-box-container` のテンプレートに、
# 公式の手順の `fetch_site` ツールと、日本語のコメントを足したものです。
# 手順: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-box.html

# セッションごとのエージェントを使い回すためのキャッシュ。
from functools import lru_cache

# Strands Agents の本体（Agent）と、関数をツールとして登録するデコレータ（tool）。
from strands import Agent, tool
# 会話の履歴を切り詰めない管理方法。履歴の保存は AgentCore Memory が行う。
from strands.agent.conversation_manager.null_conversation_manager import NullConversationManager
# AgentCore Runtime の決まり（POST /invocations、GET /ping）を実装した ASGI アプリ。
from bedrock_agentcore.runtime import BedrockAgentCoreApp
# 使うモデルを返す関数。モデル ID は model/load.py に書く。
from model.load import load_model
# 呼び出しの本文（JSON）から、プロンプトと利用者の ID を取り出す関数。
from parse import parse_payload
# AgentCore Memory を使うセッション管理を返す関数。Memory がなければ None を返す。
from memory.session import get_memory_session_manager

# モデルに渡すシステムプロンプト。テンプレートのまま。
DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant. Use tools when appropriate."

# モデルが呼べるツールの一覧。下で 1 つずつ追加する。
tools = []

# テンプレートに最初からあるツール。2 つの整数の和を返す。通信をしない。
@tool
def add_numbers(a: int, b: int) -> int:
    """Return the sum of two numbers"""
    return a + b

# 一覧に追加する。
tools.append(add_numbers)

# ここから、公式の手順で足すツール。
# 接続先を 2 つに固定する。モデルが任意の URL を指定できないようにするため。
# github: Box のプロファイルで許可する接続先。example: 許可しない接続先（拒否を確かめる）。
SITES = {
    "github": "https://api.github.com/zen",
    "example": "https://example.com",
}

# 固定した 2 つのサイトのどちらかを取得し、先頭の 500 文字を返すツール。
@tool
def fetch_site(site: str) -> str:
    """Fetch the first 500 characters from a known site. The site is "github" or "example"."""
    # 標準ライブラリだけで HTTP を呼ぶ。依存を増やさないため、関数の中で読み込む。
    import urllib.request
    # 名前から URL を引く。一覧にない名前は None になる。
    url = SITES.get(site)
    # 一覧にない名前の場合は、通信をせずに、その旨の文字列を返す。
    if url is None:
        return f"UNKNOWN SITE: {site}"
    try:
        # 10 秒で打ち切る。Box の中からの通信は、Box のプロキシを通って外に出る。
        with urllib.request.urlopen(url, timeout=10) as r:
            # 先頭の 500 バイトを読み、UTF-8 として文字列にする。読めないバイトは置き換える。
            return r.read(500).decode("utf-8", "replace")
    except Exception as e:
        # Box が接続を拒否した場合は、ここに来る（Tunnel connection failed: 403 Forbidden）。
        # 例外を外に出さず、種類と内容を文字列で返す。モデルが結果をそのまま報告できるようにするため。
        return f"FETCH FAILED: {type(e).__name__}: {e}"

# 一覧に追加する。
tools.append(fetch_site)

# 会話の管理方法を作る。履歴を切り詰めない。
def _make_conversation_manager():
    return NullConversationManager()

# セッション ID と利用者の ID の組ごとに、エージェントを 1 つ作って使い回す（最大 128 組）。
@lru_cache(maxsize=128)
def _get_agent(session_id: str, actor_id: str) -> Agent:
    """Given a session_id and actor_id, return or construct the corresponding Strands agent.
    Note: caching helps avoid repeated identity fetches on non-bedrock model loads
    and supports in-memory session management for local dev."""
    return Agent(
        # 使うモデル。
        model=load_model(),
        # AgentCore Memory に会話を保存する管理。実行する PC での実行では None になる。
        session_manager=get_memory_session_manager(session_id, actor_id),
        # 履歴を切り詰めない。
        conversation_manager=_make_conversation_manager(),
        # システムプロンプト。
        system_prompt=DEFAULT_SYSTEM_PROMPT,
        # 上で登録したツール（add_numbers、fetch_site）。
        tools=tools,
    )

# Runtime が呼ぶアプリを組み立てる。
def create_app():
    # AgentCore Runtime 用のアプリを作る。
    app = BedrockAgentCoreApp()
    # アプリのロガー。Runtime のロググループに出力される。
    log = app.logger

    # POST /invocations で呼ばれる関数として登録する。
    @app.entrypoint
    async def invoke(payload, context):
        log.info("Invoking Agent.....")

        # セッション ID はヘッダーから渡される。ない場合は固定の値を使う。
        session_id = getattr(context, "session_id", None) or "default-session"
        # 本文から、プロンプトと利用者の ID を取り出す。
        prompt, actor_id = parse_payload(payload)

        log.info(f"Invoking with session_id={session_id} and actor_id={actor_id}")
        # この組のエージェントを取得する（なければ作る）。
        agent = _get_agent(session_id, actor_id)

        # エージェントを実行し、途中のイベントを順に返す（ストリーミング）。
        async for event in agent.stream_async(prompt):
            # モデルからのイベント（"event" を持つ辞書）以外は返さない。
            if not isinstance(event, dict) or "event" not in event:
                continue
            # 中身のないブロックの開始は返さない。
            cbs = event["event"].get("contentBlockStart")
            if cbs is not None and not cbs.get("start"):
                continue
            # 呼び出し元に 1 件返す。
            yield event

    return app

# モジュールの読み込み時にアプリを作る。uvicorn が `main:app` として読み込む。
app = create_app()
# 直接実行した場合は、開発用のサーバーを起動する。
if __name__ == "__main__":
    app.run()
