# Gateway の応答を、許可・拒否・エラーに分類する処理のテスト。応答の文面は、実際に返ったものを使う。
import json

from temporal_check import judge


def body(payload):
    return json.dumps(payload)


ALLOWED = body(
    {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {
            "isError": False,
            "content": [{"type": "text", "text": '{"claimId":"C-1001","status":"DISBURSED","amountCents":50000}'}],
        },
    }
)
DEFAULT_DENY = body(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "error": {
            "code": -32002,
            "message": "Tool Execution Denied: Tool call not allowed due to policy enforcement "
            "[No policy applies to the request (denied by default).]",
        },
    }
)
FORBID_DENY = body(
    {
        "jsonrpc": "2.0",
        "id": 5,
        "error": {
            "code": -32002,
            "message": "Tool Execution Denied: Tool call not allowed due to policy enforcement "
            "[Policy evaluation denied due to forbid_disburse_over_limit-4bmz2hglkv]",
        },
    }
)
SESSION_REQUIRED = body(
    {
        "jsonrpc": "2.0",
        "id": 6,
        "error": {
            "code": -32006,
            "message": "Tool Execution Denied: Policy Evaluation rejected the request as invalid "
            "[sessionId is required when temporal policies are enabled]",
        },
    }
)
MALFORMED = body({"jsonrpc": "2.0", "id": 7, "error": {"code": -32600, "message": "Invalid request - Malformed JSON-RPC request"}})


def test_allowed_response():
    # ツールが実行された応答は ALLOW。ツールの出力を辞書で取り出す。
    outcome = judge.classify(200, ALLOWED)
    assert outcome.decision == "ALLOW"
    assert outcome.reason == "tool_executed"
    assert outcome.tool_output == {"claimId": "C-1001", "status": "DISBURSED", "amountCents": 50000}


def test_default_deny():
    # 当てはまる permit がない拒否は、既定の拒否として分類する。
    outcome = judge.classify(200, DEFAULT_DENY)
    assert outcome.decision == "DENY"
    assert outcome.reason == "default_deny"
    assert outcome.policy_names == []


def test_forbid_deny_extracts_policy_name():
    # forbid による拒否は、応答に含まれるポリシーの ID から、末尾の乱数を除いた名前を取り出す。
    outcome = judge.classify(200, FORBID_DENY)
    assert outcome.decision == "DENY"
    assert outcome.reason == "forbid"
    assert outcome.policy_names == ["forbid_disburse_over_limit"]


def test_forbid_deny_with_two_policies():
    # 複数の forbid が当てはまった場合に備え、区切られた ID をすべて取り出す。
    text = body(
        {
            "error": {
                "code": -32002,
                "message": "Tool Execution Denied: Tool call not allowed due to policy enforcement "
                "[Policy evaluation denied due to forbid_a-aaaaaaaaaa, forbid_b-bbbbbbbbbb]",
            }
        }
    )
    assert judge.classify(200, text).policy_names == ["forbid_a", "forbid_b"]


def test_session_required_is_error_not_deny():
    # セッション ID がない要求は、ポリシーの拒否ではなく、要求の不備（エラー）として分類する。
    outcome = judge.classify(200, SESSION_REQUIRED)
    assert outcome.decision == "ERROR"
    assert outcome.reason == "session_required"


def test_malformed_request():
    # HTTP 400 は、要求の形式の誤りとして分類する。
    outcome = judge.classify(400, MALFORMED)
    assert outcome.decision == "ERROR"
    assert outcome.reason == "invalid_request"


def test_conflict_is_session_invalidated():
    # HTTP 409 は、時系列ポリシーの変更でセッションが無効になったことを表す。
    outcome = judge.classify(409, body({"message": "conflict"}))
    assert outcome.decision == "ERROR"
    assert outcome.reason == "session_invalidated"


def test_tool_error():
    # ツールが実行されてエラーを返した場合は、許可でも拒否でもなく、エラーとして分類する。
    text = body({"result": {"isError": True, "content": [{"type": "text", "text": "boom"}]}})
    outcome = judge.classify(200, text)
    assert outcome.decision == "ERROR"
    assert outcome.reason == "tool_error"


def test_non_json_body():
    # JSON でない本文（プロキシのエラーページなど）でも、例外にしない。
    outcome = judge.classify(502, "<html>Bad Gateway</html>")
    assert outcome.decision == "ERROR"
    assert outcome.reason == "http_502"


def test_event_stream_body():
    # 応答が SSE（data: の行）で返った場合も、中の JSON を読む。
    outcome = judge.classify(200, "event: message\ndata: " + ALLOWED + "\n\n")
    assert outcome.decision == "ALLOW"


def test_unknown_error_keeps_message():
    # 分類できないエラーは、文面をそのまま残す。
    text = body({"error": {"code": -32603, "message": "Internal error"}})
    outcome = judge.classify(200, text)
    assert outcome.decision == "ERROR"
    assert outcome.reason == "jsonrpc_-32603"
    assert outcome.message == "Internal error"


def test_session_invalidated_by_policy_change():
    # 時系列ポリシーを追加したあと、変更前のセッション ID で呼ぶと、HTTP 200 と JSON-RPC のエラー -32005 が返る。
    text = body(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "error": {
                "code": -32005,
                "message": "Policies were updated after the session started. Start a new session and retry.",
            },
        }
    )
    outcome = judge.classify(200, text)
    assert outcome.decision == "ERROR"
    assert outcome.reason == "session_invalidated"


def test_policy_id_suffix_with_underscore():
    # ポリシーの ID の末尾の 10 文字には、アンダースコアが入ることがある。
    text = body(
        {
            "error": {
                "code": -32002,
                "message": "Tool Execution Denied: Tool call not allowed due to policy enforcement "
                "[Policy evaluation denied due to forbid_disburse_after_payout-u_p9hx0gw7]",
            }
        }
    )
    assert judge.classify(200, text).policy_names == ["forbid_disburse_after_payout"]
