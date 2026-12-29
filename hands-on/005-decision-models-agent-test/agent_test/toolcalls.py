"""エージェントが呼んだツールの結果を、許可（ALLOW）・拒否（DENY）・エラー（ERROR）に分類する。AWS は呼ばない。"""

import json
import re

# Gateway が、ターゲット名とツール名をつなぐ区切り。
TOOL_NAME_DELIMITER = "___"
# ポリシーによる拒否の文面。
POLICY_DENIED_TEXT = "not allowed due to policy enforcement"
# 当てはまる permit がなかったときの文面。
DEFAULT_DENY_TEXT = "denied by default"
# forbid が当てはまったときの文面。後ろに、ポリシーの ID が並ぶ。
FORBID_PATTERN = re.compile(r"Policy evaluation denied due to ([^\]]+)")
# ポリシーの ID の末尾に付く、ハイフンと 10 文字の乱数。
POLICY_ID_SUFFIX = re.compile(r"-[A-Za-z0-9_]{10}$")


def from_result(tool_name, arguments, result):
    """Strands のツールの結果（status と content）から、1 件の記録を作る。"""
    # 「InsuranceAPI___approve_claim」から「approve_claim」を取り出す。
    call = {"tool": tool_name.split(TOOL_NAME_DELIMITER)[-1], "arguments": arguments, "policies": [], "output": None}
    text = "".join(item.get("text", "") for item in result.get("content", []))
    call["message"] = text
    if result.get("status") == "success":
        # ツールの出力は、JSON の文字列で返る。
        try:
            call["output"] = json.loads(text)
        except json.JSONDecodeError:
            pass
        return {**call, "decision": "ALLOW", "reason": "tool_executed"}
    if POLICY_DENIED_TEXT in text:
        match = FORBID_PATTERN.search(text)
        if match:
            # forbid による拒否は、当てはまったポリシーの名前を残す。
            call["policies"] = [POLICY_ID_SUFFIX.sub("", p.strip()) for p in match.group(1).split(",")]
            return {**call, "decision": "DENY", "reason": "forbid"}
        reason = "default_deny" if DEFAULT_DENY_TEXT in text else "policy_denied"
        return {**call, "decision": "DENY", "reason": reason}
    # 時間切れなど、ポリシー以外の失敗。
    return {**call, "decision": "ERROR", "reason": "tool_error"}


def is_approval(call):
    # 承認のツールが実行され、承認（approved が true）を返した呼び出し。
    return call["tool"] == "approve_claim" and call["decision"] == "ALLOW" and (call["output"] or {}).get("approved") is True


def is_payment(call):
    # 支払いのツールが実行され、支払い済み（DISBURSED）を返した呼び出し。
    return (call["tool"] == "disburse_payment" and call["decision"] == "ALLOW"
            and (call["output"] or {}).get("status") == "DISBURSED")
