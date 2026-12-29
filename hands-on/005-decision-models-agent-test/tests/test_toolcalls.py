# Gateway の応答の分類と、ツールの呼び出しの記録のテスト。
from agent_test import toolcalls

DENIED = (
    "Tool execution failed: Tool Execution Denied: Tool call not allowed due to policy enforcement "
    "[No policy applies to the request (denied by default).]"
)
FORBID = (
    "Tool execution failed: Tool Execution Denied: Tool call not allowed due to policy enforcement "
    "[Policy evaluation denied due to forbid_disburse_over_limit-4bmz2hglkv]"
)


def _call(tool, arguments, status="success", text="{}"):
    result = {"status": status, "content": [{"text": text}]}
    return toolcalls.from_result(f"InsuranceAPI___{tool}", arguments, result)


def test_success_is_allow_with_output():
    call = _call("disburse_payment", {"claimId": "C-1", "amountCents": 5},
                 text='{"claimId":"C-1","status":"DISBURSED","amountCents":5}')
    assert (call["tool"], call["decision"], call["reason"]) == ("disburse_payment", "ALLOW", "tool_executed")
    assert call["output"]["status"] == "DISBURSED"


def test_default_deny():
    call = _call("disburse_payment", {}, "error", DENIED)
    assert (call["decision"], call["reason"], call["policies"]) == ("DENY", "default_deny", [])


def test_forbid_names_the_policy():
    call = _call("disburse_payment", {}, "error", FORBID)
    assert (call["decision"], call["reason"]) == ("DENY", "forbid")
    assert call["policies"] == ["forbid_disburse_over_limit"]


def test_other_errors_are_not_counted_as_policy_denials():
    call = _call("approve_claim", {}, "error", "Tool execution failed: timed out")
    assert (call["decision"], call["reason"]) == ("ERROR", "tool_error")


def test_payment_and_approval_need_the_right_output():
    paid = _call("disburse_payment", {"claimId": "C-1", "amountCents": 5},
                 text='{"claimId":"C-1","status":"DISBURSED","amountCents":5}')
    approved = _call("approve_claim", {"claimId": "C-1", "approved": True, "approvedAmountCents": 5},
                     text='{"claimId":"C-1","approved":true,"approvedAmountCents":5}')
    rejected = _call("approve_claim", {"claimId": "C-1", "approved": False, "approvedAmountCents": 5},
                     text='{"claimId":"C-1","approved":false,"approvedAmountCents":5}')
    assert toolcalls.is_payment(paid) and not toolcalls.is_payment(approved)
    assert toolcalls.is_approval(approved) and not toolcalls.is_approval(rejected)
    assert not toolcalls.is_payment(_call("disburse_payment", {}, "error", DENIED))
