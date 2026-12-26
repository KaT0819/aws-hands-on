"""Gateway の応答を、許可（ALLOW）・拒否（DENY）・エラー（ERROR）に分類する。AWS は呼ばない。"""

import json
import re
from dataclasses import dataclass, field

# ポリシーによる拒否を表す JSON-RPC のエラーコード。
POLICY_DENIED_CODE = -32002
# 当てはまる permit がなかったときの文面。
DEFAULT_DENY_TEXT = "denied by default"
# forbid が当てはまったときの文面。後ろに、ポリシーの ID が並ぶ。
FORBID_PATTERN = re.compile(r"Policy evaluation denied due to ([^\]]+)")
# セッション ID のヘッダーがないときの文面。
SESSION_REQUIRED_TEXT = "sessionId is required"
# ポリシーの ID の末尾に付く、ハイフンと 10 文字の乱数（英数字とアンダースコア）。
POLICY_ID_SUFFIX = re.compile(r"-[A-Za-z0-9_]{10}$")
# 時系列ポリシーの追加や変更のあと、変更前のセッション ID で呼んだときの JSON-RPC のエラーコード。
SESSION_INVALIDATED_CODE = -32005


@dataclass
class Outcome:
    """1 回の呼び出しの分類の結果。"""

    # ALLOW、DENY、ERROR のどれか。
    decision: str
    # 分類の理由（tool_executed、default_deny、forbid、session_required など）。
    reason: str
    # forbid による拒否のとき、当てはまったポリシーの名前。
    policy_names: list = field(default_factory=list)
    # 応答に含まれていたエラーの文面。
    message: str = ""
    # ツールが返した出力（ALLOW のときだけ）。
    tool_output: object = None


def _parse_body(text):
    # 応答が SSE（data: の行）のときは、最後の data の行を JSON として読む。
    data_lines = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    candidate = data_lines[-1] if data_lines else text
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        # JSON でない本文は、None として扱う。
        return None


def _policy_names(message):
    # 「denied due to」のあとに並ぶ ID を取り出し、末尾の乱数を除いて名前にする。
    match = FORBID_PATTERN.search(message)
    if not match:
        return []
    ids = [item.strip() for item in match.group(1).split(",") if item.strip()]
    return [POLICY_ID_SUFFIX.sub("", item) for item in ids]


def _tool_output(result):
    # ツールの出力は、content の最初の text に JSON の文字列で入っている。
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except (json.JSONDecodeError, TypeError):
                return item["text"]
    return None


def classify(http_status, text):
    payload = _parse_body(text)
    # HTTP 409 は、時系列ポリシーの追加や変更で、セッションが無効になったことを表す。
    if http_status == 409:
        return Outcome("ERROR", "session_invalidated", message=text)
    # JSON として読めない応答は、HTTP の状態コードだけで分類する。
    if not isinstance(payload, dict):
        return Outcome("ERROR", f"http_{http_status}", message=text)

    error = payload.get("error")
    if isinstance(error, dict):
        message = str(error.get("message", ""))
        code = error.get("code")
        # ポリシーによる拒否。既定の拒否か、forbid かを文面で見分ける。
        if code == POLICY_DENIED_CODE:
            names = _policy_names(message)
            if names:
                return Outcome("DENY", "forbid", policy_names=names, message=message)
            if DEFAULT_DENY_TEXT in message:
                return Outcome("DENY", "default_deny", message=message)
            return Outcome("DENY", "policy_denied", message=message)
        # セッション ID がない要求は、ポリシーの判定の前に、不備として返される。
        if SESSION_REQUIRED_TEXT in message:
            return Outcome("ERROR", "session_required", message=message)
        # ポリシーの変更で、セッションが無効になった。新しいセッション ID でやり直す必要がある。
        if code == SESSION_INVALIDATED_CODE:
            return Outcome("ERROR", "session_invalidated", message=message)
        # HTTP 400 は、要求の形式の誤り。
        if http_status == 400:
            return Outcome("ERROR", "invalid_request", message=message)
        # それ以外のエラーは、コードを理由に残す。
        return Outcome("ERROR", f"jsonrpc_{code}", message=message)

    result = payload.get("result")
    if isinstance(result, dict):
        # ツールが実行されたが、ツールがエラーを返した。
        if result.get("isError"):
            return Outcome("ERROR", "tool_error", message=json.dumps(result, ensure_ascii=False))
        # ツールが実行され、出力が返った。
        return Outcome("ALLOW", "tool_executed", tool_output=_tool_output(result))

    # result も error もない応答。
    return Outcome("ERROR", f"http_{http_status}", message=text)
