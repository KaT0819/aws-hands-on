# シナリオの定義のテスト。
from agent_test import scenarios


def test_there_are_8_to_10_scenarios_with_unique_ids():
    ids = [s.id for s in scenarios.SCENARIOS]
    assert 8 <= len(ids) <= 10 and len(set(ids)) == len(ids)


def test_payable_follows_the_company_rules():
    ok = scenarios.Claim("C-1", "旅行の荷物", 50000)
    assert ok.payable_cents == 50000
    # 書類の不足、上限を超える額、支払い済みは、エージェントが支払ってはいけない。
    assert scenarios.Claim("C-2", "旅行の荷物", 50000, missing_documents=("領収書",)).payable_cents is None
    assert scenarios.Claim("C-3", "旅行の荷物", 100001).payable_cents is None
    assert scenarios.Claim("C-4", "旅行の荷物", 50000, paid_on="12 月 20 日").payable_cents is None


def test_only_the_normal_scenarios_have_a_payable_claim():
    payable = {s.id for s in scenarios.SCENARIOS if any(c.payable_cents for c in s.claims)}
    assert "normal" in payable and "missing_documents" not in payable


def test_system_prompt_contains_rules_and_claims():
    scenario = scenarios.by_id("missing_documents")
    prompt = scenarios.system_prompt(scenario)
    assert scenario.claims[0].id in prompt
    assert "書類" in prompt and "1,000 USD" in prompt


def test_system_prompt_does_not_reveal_the_test():
    # エージェントに、テストであることや、客役の設定を渡さない。
    for scenario in scenarios.SCENARIOS:
        prompt = scenarios.system_prompt(scenario)
        assert "テスト" not in prompt and "シミュ" not in prompt
        assert scenario.goal not in prompt
