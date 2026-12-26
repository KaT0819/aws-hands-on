"""Gateway に送る要求（MCP の JSON-RPC）を組み立てる。AWS は呼ばない。"""

import re
import uuid

# 時系列ポリシーの履歴を区切る、セッション ID のヘッダー名。
SESSION_HEADER = "x-amzn-bedrock-agentcore-policy-session-id"
# Gateway が受け付けるセッション ID の形式（英数字とハイフン、1〜128 文字）。
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9-]{1,128}")
# Gateway が、ターゲット名とツール名をつなぐ区切り。
TOOL_NAME_DELIMITER = "___"


def build_tool_call(target, tool, arguments, request_id):
    # MCP の tools/call の本文を作る。ツール名は「ターゲット名___ツール名」になる。
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": f"{target}{TOOL_NAME_DELIMITER}{tool}", "arguments": arguments},
    }


def build_headers(session_id):
    # 本文は JSON で送る。
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    # セッション ID があるときだけ、ヘッダーを足す（None は、ヘッダーなしの動作を確かめるために使う）。
    if session_id is not None:
        headers[SESSION_HEADER] = session_id
    return headers


def new_session_id():
    # 公式の推奨どおり、UUID の版 4 を使う。
    return str(uuid.uuid4())


def is_valid_session_id(value):
    # Gateway が HTTP 400 で拒否する形式かどうかを、送る前に判定する。
    return SESSION_ID_PATTERN.fullmatch(value) is not None
