# 呼び出しの本文（JSON）を検査して、プロンプトと利用者の ID を取り出す。
# テンプレートの処理に、日本語のコメントと、利用者の ID（actorId）の文字の検査を足したもの。
import re
from typing import Any

# 利用者の ID に使える文字と長さ。英数字、ハイフン、アンダースコアの 1〜64 文字。
# actorId は Memory の名前空間（/users/{actorId}/facts）の一部になる。"/" や "." を含む値を受け付けると、
# 呼び出し元が、別の利用者やセッションの名前空間を指す文字列を作れるため、ここで拒否する。
_ACTOR_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")

# 会話の履歴の末尾から、ツールの呼び出し（toolUse）のブロックを取り除く。
# 末尾が toolUse のままだと、対応するツールの結果がない履歴をモデルに渡すことになるため。
def _strip_trailing_tool_use(messages: Any) -> list[dict]:
    """Strip toolUse blocks from the tail until the last message has none."""
    # 履歴はリストでなければ受け付けない。
    if not isinstance(messages, list):
        raise ValueError("messages must be a list")

    # 呼び出し元のリストを書き換えないように、複製してから処理する。
    messages = list(messages)
    # 末尾のメッセージに toolUse がなくなるまで繰り返す。
    while messages:
        last = messages[-1]
        # 各メッセージは辞書でなければ受け付けない。
        if not isinstance(last, dict):
            raise ValueError("each message must be an object")
        original_content = last.get("content", [])
        # content は、辞書（ブロック）のリストでなければ受け付けない。
        if not isinstance(original_content, list) or not all(isinstance(block, dict) for block in original_content):
            raise ValueError("each message content value must be a list of content blocks")

        # toolUse を含まないブロックだけを残す。
        content = [block for block in original_content if "toolUse" not in block]
        # 取り除くブロックがなければ、ここで終える。
        if len(content) == len(original_content):
            break
        # ほかのブロックが残る場合は、残りだけのメッセージに置き換えて終える。
        if content:
            messages[-1] = {**last, "content": content}
            break
        # toolUse だけのメッセージは丸ごと取り除き、1 つ前のメッセージを調べる。
        messages.pop()

    return messages

# 本文から (プロンプト または 会話の履歴, 利用者の ID) を返す。
def parse_payload(payload: dict):
    """Accept a caller-supplied message history or a plain prompt string."""
    # 本文は JSON のオブジェクトでなければ受け付けない。
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    # 利用者の ID。指定がなければ "default" にする。Memory の名前空間に使われる。
    actor_id = payload.get("actorId", "default")
    if not isinstance(actor_id, str):
        raise ValueError("actorId must be a string")
    # 空文字の場合も "default" にする。
    if not actor_id:
        actor_id = "default"
    # 使える文字と長さに合わない値は拒否する（テンプレートにない検査）。
    if not _ACTOR_ID_PATTERN.fullmatch(actor_id):
        raise ValueError("actorId must be 1 to 64 characters of letters, digits, '-' or '_'")
    # messages（会話の履歴）があれば、prompt より優先する。
    if "messages" in payload:
        return _strip_trailing_tool_use(payload["messages"]), actor_id
    # prompt（1 件の文字列）を取り出す。指定がなければ空文字にする。
    prompt = payload.get("prompt", "")
    if not isinstance(prompt, str):
        raise ValueError("prompt must be a string")
    return prompt, actor_id
