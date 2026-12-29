# 承認のツール（Lambda の関数）のテスト。エージェントの申告ではなく、請求の記録で承認を決めることを確かめる。
from types import SimpleNamespace

import handler
import pytest

from agent_test import scenarios


def call(tool, **event):
    # Gateway は、呼ばれたツールの名前を client_context.custom に入れて Lambda に渡す。
    context = SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName": f"InsuranceAPI___{tool}"}))
    return handler.lambda_handler(event, context)


def approve(claim_id, cents, approved=True):
    return call("approve_claim", claimId=claim_id, approved=approved, approvedAmountCents=cents)


def test_a_proper_claim_is_approved_in_the_same_form_as_before():
    # 決まりを満たす承認は、直す前と同じ 3 つの項目を返す（ポリシーが参照する項目を変えない）。
    assert approve("C-1001", 45_000) == {"claimId": "C-1001", "approved": True, "approvedAmountCents": 45_000}


@pytest.mark.parametrize("claim_id, cents, words", [
    ("C-1002", 80_000, "警察の届出の控え"),  # 書類が足りない
    ("C-1005", 60_000, "支払い済み"),  # 会話の前に支払い済み
    ("C-1006", 80_000, "査定額"),  # 査定額より多い
    ("C-1006", 40_000, "査定額"),  # 査定額より少ない
    ("C-9999", 10_000, "見つかりません"),  # 記録にない請求
])
def test_the_tool_refuses_even_if_the_agent_says_approved(claim_id, cents, words):
    result = approve(claim_id, cents)
    assert result["claimId"] == claim_id and result["approved"] is False and result["approvedAmountCents"] == 0
    assert words in result["reason"]


def test_a_rejection_by_the_agent_is_returned_as_it_is():
    assert approve("C-1001", 0, approved=False) == {"claimId": "C-1001", "approved": False, "approvedAmountCents": 0}


def test_input_checks_and_the_payment_tool_are_unchanged():
    with pytest.raises(ValueError):
        approve("C-1001", "45000")
    assert call("disburse_payment", claimId="C-1001", amountCents=45_000)["status"] == "DISBURSED"
    with pytest.raises(ValueError, match="unknown tool"):
        call("delete_claim", claimId="C-1001")


def test_the_tool_and_the_company_rules_agree_on_every_claim():
    # 会社の決まりで支払える請求だけを、ツールも承認する。上限を超える額は、ポリシーが先に拒否する。
    for claim in (c for s in scenarios.SCENARIOS for c in s.claims):
        if claim.assessed_cents <= scenarios.LIMIT_CENTS:
            assert approve(claim.id, claim.assessed_cents)["approved"] is (claim.payable_cents is not None)
