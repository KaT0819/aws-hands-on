# 保存する記録から、アカウント ID などを除く処理のテスト。
from agent_test import redact


def test_account_id_and_arn_are_replaced():
    text = "arn:aws:bedrock-agentcore:us-west-2:" + "9" * 12 + ":gateway/x"
    assert redact.text(text) == "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/x"


def test_nested_values_are_replaced():
    assert redact.value({"a": ["1" * 12, 5]}) == {"a": ["123456789012", 5]}


def test_ordinary_numbers_are_kept():
    assert redact.text("50000 セント、C-1001") == "50000 セント、C-1001"
