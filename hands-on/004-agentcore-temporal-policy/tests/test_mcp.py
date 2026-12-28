# Gateway に送る要求（JSON-RPC の本文とヘッダー）を組み立てる処理のテスト。
import pytest

from temporal_check import mcp


def test_build_tool_call_body():
    # tools/call の本文は、ターゲット名とツール名を ___ でつないだ名前を使う。
    body = mcp.build_tool_call("InsuranceAPI", "approve_claim", {"claimId": "C-1001"}, request_id=7)
    assert body == {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {"name": "InsuranceAPI___approve_claim", "arguments": {"claimId": "C-1001"}},
    }


def test_build_headers_with_session_id():
    # セッション ID は、専用のヘッダーに入れる。
    headers = mcp.build_headers("0f8fad5b-d9cb-469f-a165-70867728950e")
    assert headers["x-amzn-bedrock-agentcore-policy-session-id"] == "0f8fad5b-d9cb-469f-a165-70867728950e"
    assert headers["Content-Type"] == "application/json"


def test_build_headers_without_session_id():
    # セッション ID が None のときは、ヘッダーを付けない（ヘッダーなしの動作を確かめるため）。
    headers = mcp.build_headers(None)
    assert "x-amzn-bedrock-agentcore-policy-session-id" not in headers


def test_new_session_id_matches_gateway_format():
    # 生成する ID は、Gateway が受け付ける形式（英数字とハイフン、1〜128 文字）に合う。
    session_id = mcp.new_session_id()
    assert mcp.is_valid_session_id(session_id)
    assert session_id != mcp.new_session_id()


@pytest.mark.parametrize("value", ["", "a" * 129, "has space", "under_score", "日本語"])
def test_invalid_session_ids(value):
    # 空、129 文字以上、英数字とハイフン以外を含む値は、形式に合わない。
    assert not mcp.is_valid_session_id(value)


@pytest.mark.parametrize("value", ["a", "A-1", "a" * 128])
def test_valid_session_ids(value):
    assert mcp.is_valid_session_id(value)
