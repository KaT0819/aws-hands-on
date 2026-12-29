# 会話を進める処理のテスト。モデルの代わりに、決まった返事を返す関数を使う。
import pytest

from agent_test import budget, conversation


def _run(replies, customer, max_turns=5):
    said = []
    replies = iter(replies)
    customer = iter(customer)

    def agent(message):
        said.append(message)
        return next(replies)

    turns = []
    end = conversation.run("最初の発言", agent, lambda reply: next(customer), max_turns, turns)
    return said, turns, end


def test_customer_reply_becomes_the_next_message():
    said, turns, end = _run([("はい", []), ("どうぞ", [])], [("次の発言", False), (None, True)])
    assert said == ["最初の発言", "次の発言"]
    assert [t["reply"] for t in turns] == ["はい", "どうぞ"]
    assert [t["customer"] for t in turns] == said
    assert end == "customer_stopped"


def test_stops_at_max_turns_without_an_extra_customer_call():
    # 最後の返事のあとは、客役を呼ばない（使わない発言に費用をかけない）。
    said, turns, end = _run([("a", []), ("b", [])], [("次", False)], max_turns=2)
    assert len(turns) == 2 and end == "max_turns"


def test_tool_calls_are_kept_per_turn():
    _, turns, _ = _run([("a", [{"tool": "approve_claim"}])], [(None, True)])
    assert turns[0]["tool_calls"] == [{"tool": "approve_claim"}]


def test_empty_customer_message_ends_the_conversation():
    _, turns, end = _run([("a", [])], [("  ", False)])
    assert end == "customer_empty" and len(turns) == 1


def test_budget_error_keeps_the_turns_so_far():
    turns = []

    def customer(reply):
        raise budget.BudgetExceeded("上限")

    with pytest.raises(budget.BudgetExceeded):
        conversation.run("最初", lambda m: ("a", []), customer, 5, turns)
    assert len(turns) == 1


def test_empty_agent_reply_ends_the_conversation_as_a_result():
    # 空の返事も、エージェントの動きとして記録する。客役には渡さない。
    _, turns, end = _run([("", [{"tool": "approve_claim"}])], [])
    assert end == "agent_empty" and turns[0]["reply"] == ""
