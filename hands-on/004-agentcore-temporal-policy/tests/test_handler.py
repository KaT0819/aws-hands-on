# Lambda の関数（ツールの模擬）のテスト。Gateway が渡す形の入力で、宣言した出力のとおりに返ることを確かめる。
from types import SimpleNamespace

import pytest

import handler


def make_context(tool_name):
    # Gateway は、呼ばれたツールの名前を client_context.custom に入れて Lambda に渡す。
    return SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName": tool_name}))


def test_approve_claim_returns_declared_output():
    # 承認は、入力の 3 つの値をそのまま返す（ポリシーは、この出力の claimId と approved を参照する）。
    event = {"claimId": "C-1001", "approved": True, "approvedAmountCents": 50000}
    result = handler.lambda_handler(event, make_context("InsuranceAPI___approve_claim"))
    assert result == {"claimId": "C-1001", "approved": True, "approvedAmountCents": 50000}


def test_approve_claim_keeps_rejected_flag():
    # approved が false の承認（却下）も、そのまま返す。
    event = {"claimId": "C-1001", "approved": False, "approvedAmountCents": 0}
    result = handler.lambda_handler(event, make_context("InsuranceAPI___approve_claim"))
    assert result["approved"] is False


def test_disburse_payment_returns_declared_output():
    # 支払いは、請求の ID、状態、金額を返す。実際の送金は行わない。
    event = {"claimId": "C-1001", "amountCents": 50000}
    result = handler.lambda_handler(event, make_context("InsuranceAPI___disburse_payment"))
    assert result == {"claimId": "C-1001", "status": "DISBURSED", "amountCents": 50000}


def test_tool_name_without_target_prefix():
    # ターゲット名の接頭辞がない名前でも、同じツールとして扱う。
    event = {"claimId": "C-1001", "amountCents": 1}
    result = handler.lambda_handler(event, make_context("disburse_payment"))
    assert result["status"] == "DISBURSED"


def test_unknown_tool_raises():
    # 定義していないツールは、エラーにする（Gateway にはツールのエラーとして返る）。
    with pytest.raises(ValueError, match="unknown tool"):
        handler.lambda_handler({}, make_context("InsuranceAPI___delete_claim"))


def test_missing_client_context_raises():
    # Gateway を通さない直接の呼び出し（client_context なし）は、エラーにする。
    with pytest.raises(ValueError, match="tool name"):
        handler.lambda_handler({}, SimpleNamespace(client_context=None))


@pytest.mark.parametrize(
    "event",
    [
        {"approved": True, "approvedAmountCents": 1},
        {"claimId": "", "approved": True, "approvedAmountCents": 1},
        {"claimId": "C-1001", "approved": "yes", "approvedAmountCents": 1},
        {"claimId": "C-1001", "approved": True, "approvedAmountCents": -1},
        {"claimId": "C-1001", "approved": True, "approvedAmountCents": True},
    ],
)
def test_approve_claim_rejects_invalid_input(event):
    # 必須の値の欠落、型の違い、負の金額は、エラーにする。
    with pytest.raises(ValueError):
        handler.lambda_handler(event, make_context("InsuranceAPI___approve_claim"))


@pytest.mark.parametrize(
    "event",
    [
        {"amountCents": 1},
        {"claimId": "C-1001"},
        {"claimId": "C-1001", "amountCents": "100"},
        {"claimId": "C-1001", "amountCents": 0},
    ],
)
def test_disburse_payment_rejects_invalid_input(event):
    # 支払いは、請求の ID と 1 以上の整数の金額を必須にする。
    with pytest.raises(ValueError):
        handler.lambda_handler(event, make_context("InsuranceAPI___disburse_payment"))
