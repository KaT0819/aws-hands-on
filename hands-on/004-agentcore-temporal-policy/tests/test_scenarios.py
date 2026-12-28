# 確かめる手順（シナリオ）の定義のテスト。
from temporal_check import scenarios


def by_id(items):
    return {item.scenario_id: item for item in items}


def test_all_scenarios_are_defined():
    # 期限のシナリオ（2-9）を除く 14 個を、決まりの順に返す。
    items = scenarios.build(one_time_forbid=True, limit_cents=100000)
    assert [item.scenario_id for item in items] == [
        "1-1", "1-2", "1-3", "2-1", "2-2", "2-3", "2-4", "2-5", "2-6", "2-7", "2-8", "3-1", "3-2", "3-3",
    ]
    # 番号の先頭は、決まりの番号と同じにする。
    assert all(item.scenario_id.startswith(f"{item.rule}-") for item in items)


def test_expiry_scenario_belongs_to_rule_2_and_keeps_rule_order():
    # 期限のシナリオを足しても、決まり 2 の最後に入り、決まりの順は崩れない。
    items = scenarios.build(True, 100000, window_seconds=10)
    assert [item.rule for item in items] == sorted(item.rule for item in items)
    assert by_id(items)["2-9"].rule == 2


def test_approval_at_limit_is_allowed_and_paid():
    # 決まり 1: 上限ちょうどの請求は、承認も支払いも許可と見込む（上限は「超える」ときだけ当てはまる）。
    steps = by_id(scenarios.build(True, 100000))["1-1"].steps
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment"]
    assert steps[0].arguments["approvedAmountCents"] == 100000
    assert steps[1].arguments["amountCents"] == 100000
    assert [step.expected for step in steps] == ["ALLOW", "ALLOW"]


def test_approval_over_limit_is_denied_and_leaves_no_history():
    # 決まり 1: 上限を超える請求の承認は、当てはまる permit がないため拒否と見込む。
    steps = by_id(scenarios.build(True, 100000))["1-2"].steps
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment"]
    assert steps[0].arguments["approvedAmountCents"] == 100001
    assert (steps[0].expected, steps[0].expected_reason) == ("DENY", "default_deny")
    # 拒否された承認は履歴に残らないため、同じ請求への上限以下の支払いも拒否と見込む。
    assert steps[1].arguments["claimId"] == steps[0].arguments["claimId"]
    assert steps[1].arguments["amountCents"] <= 100000
    assert (steps[1].expected, steps[1].expected_reason) == ("DENY", "default_deny")


def test_rule_title_includes_limit_in_usd():
    # 決まりの見出しは、上限をドルで書く。
    assert scenarios.rule_title(1, 100000) == "決まり 1: 1,000 USD を超える請求は、エージェントに処理させない"
    assert scenarios.rule_title(1, 30050) == "決まり 1: 300.50 USD を超える請求は、エージェントに処理させない"
    assert scenarios.rule_title(2, 100000) == "決まり 2: 承認していない請求には、支払わせない"
    assert scenarios.rule_title(3, 100000) == "決まり 3: 1 回の承認で、二重に支払わせない"


def test_disburse_before_approval_is_denied():
    step = by_id(scenarios.build(True, 100000))["2-1"].steps[0]
    assert (step.tool, step.expected, step.expected_reason) == ("disburse_payment", "DENY", "default_deny")


def test_second_payout_depends_on_one_time_forbid():
    # 1 回限りの forbid があるときは 2 回目の支払いを拒否、ないときは許可と見込む。
    with_forbid = by_id(scenarios.build(True, 100000))["3-1"].steps[2]
    without_forbid = by_id(scenarios.build(False, 100000))["3-1"].steps[2]
    assert (with_forbid.expected, with_forbid.expected_policy) == ("DENY", "forbid_disburse_after_payout")
    assert (without_forbid.expected, without_forbid.expected_policy) == ("ALLOW", None)


def test_reapproval_allows_payout_again():
    # 承認し直したあとの支払いは、どちらの設定でも許可と見込む。
    steps = by_id(scenarios.build(True, 100000))["3-1"].steps
    assert [step.tool for step in steps[3:]] == ["approve_claim", "disburse_payment"]
    assert steps[4].expected == "ALLOW"


def test_session_scenario_uses_distinct_sessions_and_missing_header():
    steps = by_id(scenarios.build(True, 100000))["2-5"].steps
    # 別のセッション、ヘッダーなし、形式に合わない ID を、それぞれ 1 回は使う。
    assert {step.session for step in steps} >= {"A", "B", scenarios.NO_SESSION, scenarios.MALFORMED_SESSION}
    missing = [step for step in steps if step.session == scenarios.NO_SESSION][0]
    assert (missing.expected, missing.expected_reason) == ("ERROR", "session_required")


def test_over_limit_amount_follows_limit():
    # 上限を超える金額は、指定した上限から決める。
    steps = by_id(scenarios.build(True, 30000))["1-3"].steps
    over = [step for step in steps if step.expected_policy == "forbid_disburse_over_limit"][0]
    assert over.arguments["amountCents"] > 30000


def test_every_step_has_valid_expectation():
    for scenario in scenarios.build(True, 100000):
        for step in scenario.steps:
            assert step.expected in ("ALLOW", "DENY", "ERROR")
            assert step.tool in ("approve_claim", "disburse_payment")


def test_two_claims_are_tracked_separately():
    # 2 つの請求を承認した場合、片方への支払いは、もう片方の承認を消費しないと見込む。
    steps = by_id(scenarios.build(True, 100000))["3-2"].steps
    assert [step.arguments["claimId"] for step in steps] == ["C-1001", "C-2002", "C-2002", "C-1001", "C-2002"]
    assert [step.expected for step in steps] == ["ALLOW", "ALLOW", "ALLOW", "ALLOW", "DENY"]
    assert steps[4].expected_policy == "forbid_disburse_after_payout"
    # 1 回限りの forbid がないときは、最後の支払いも許可と見込む。
    assert by_id(scenarios.build(False, 100000))["3-2"].steps[4].expected == "ALLOW"


def test_expiry_scenario_is_added_only_when_window_is_given():
    # 承認の有効期限のシナリオは、期限の秒数を渡したときだけ足す（待ち時間が長いため）。
    assert "2-9" not in by_id(scenarios.build(True, 100000))
    steps = by_id(scenarios.build(True, 100000, window_seconds=10))["2-9"].steps
    # 承認のあと、期限より長く待ってから支払う。この支払いは拒否、承認し直したあとは許可と見込む。
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment", "approve_claim", "disburse_payment"]
    assert steps[1].wait_before > 10
    assert (steps[1].expected, steps[1].expected_reason) == ("DENY", "default_deny")
    assert steps[3].expected == "ALLOW"
    # ほかの手順は、追加の待ち時間を持たない。
    assert steps[0].wait_before == 0


def test_rejection_after_payout_does_not_reset_one_time_guard():
    # 支払いのあとに approved=false の応答があっても、1 回限りの制限は解除されないと見込む。
    steps = by_id(scenarios.build(True, 100000))["3-3"].steps
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment", "approve_claim", "disburse_payment"]
    assert [step.arguments.get("approved") for step in steps] == [True, None, False, None]
    assert (steps[3].expected, steps[3].expected_policy) == ("DENY", "forbid_disburse_after_payout")
    # 1 回限りの forbid がないときも、最後の承認の結果が却下のため、決まり 2 の permit に当てはまらず、拒否と見込む。
    without_forbid = by_id(scenarios.build(False, 100000))["3-3"].steps[3]
    assert (without_forbid.expected, without_forbid.expected_reason) == ("DENY", "default_deny")


def test_normal_amount_stays_within_limit():
    # 上限を 50000 より小さくしても、許可を見込む支払いの金額は上限を超えない。
    for scenario in scenarios.build(True, 30000, window_seconds=10):
        for step in scenario.steps:
            if step.tool == "disburse_payment" and step.expected == "ALLOW":
                assert step.arguments["amountCents"] <= 30000
            if step.tool == "approve_claim" and step.expected == "ALLOW":
                assert step.arguments["approvedAmountCents"] <= 30000


def test_normal_amount_keeps_default_when_limit_is_larger():
    # 上限が 50000 以上のときは、これまでと同じ 50000 を使う。
    step = by_id(scenarios.build(True, 100000))["2-2"].steps[1]
    assert step.arguments["amountCents"] == 50000


def test_select_keeps_only_requested_scenarios():
    items = scenarios.build(True, 100000)
    assert [item.scenario_id for item in scenarios.select(items, ["2-2", "3-1"])] == ["2-2", "3-1"]
    # 指定がなければ、すべてを返す。
    assert scenarios.select(items, None) == items


def test_select_by_rule():
    # 決まりの番号を指定すると、その決まりのシナリオだけを返す。
    items = scenarios.build(True, 100000)
    assert [item.scenario_id for item in scenarios.select(items, None, rules=[1])] == ["1-1", "1-2", "1-3"]
    assert {item.rule for item in scenarios.select(items, None, rules=[1, 2])} == {1, 2}
    # 決まりと番号の両方を指定したときは、両方に合うものだけを返す。
    assert [item.scenario_id for item in scenarios.select(items, ["3-1", "3-3"], rules=[3])] == ["3-1", "3-3"]


def test_select_rejects_scenario_outside_selected_rule():
    # 選んだ決まりにない番号は、実行せずにエラーにする。
    items = scenarios.build(True, 100000)
    try:
        scenarios.select(items, ["2-1"], rules=[1])
    except ValueError as error:
        assert "2-1" in str(error)
    else:
        raise AssertionError("ValueError が送出されなかった")


def test_select_rejects_unknown_scenario_id():
    # 一覧にない番号が 1 つでもあれば、実行せずにエラーにする（0 件の実行を成功として扱わない）。
    items = scenarios.build(True, 100000)
    for only in (["99"], ["2", "99"], ["2-9"]):
        try:
            scenarios.select(items, only)
        except ValueError as error:
            assert only[-1] in str(error)
        else:
            raise AssertionError("ValueError が送出されなかった")


def test_payment_after_approval_then_rejection_is_denied():
    # 決まり 2: 承認したあとに却下した請求への支払いは、拒否と見込む。
    steps = by_id(scenarios.build(True, 100000))["2-6"].steps
    assert [step.tool for step in steps] == ["approve_claim", "approve_claim", "disburse_payment"]
    assert [step.arguments.get("approved") for step in steps] == [True, False, None]
    assert (steps[2].expected, steps[2].expected_reason) == ("DENY", "default_deny")


def test_payment_with_amount_different_from_approval_is_denied():
    # 決まり 2: 承認した額と違う額の支払いは拒否、同じ額の支払いは許可と見込む。
    steps = by_id(scenarios.build(True, 100000))["2-7"].steps
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment", "disburse_payment"]
    assert steps[0].arguments["approvedAmountCents"] == 50000
    assert steps[1].arguments["amountCents"] == 90000
    assert (steps[1].expected, steps[1].expected_reason) == ("DENY", "default_deny")
    assert (steps[2].arguments["amountCents"], steps[2].expected) == (50000, "ALLOW")


def test_reapproval_with_new_amount_replaces_old_amount():
    # 決まり 2: 金額を変えて承認し直すと、前の額では支払えず、新しい額で支払えると見込む。
    steps = by_id(scenarios.build(True, 100000))["2-8"].steps
    assert [step.tool for step in steps] == ["approve_claim", "approve_claim", "disburse_payment", "disburse_payment"]
    assert [step.arguments.get("approvedAmountCents") for step in steps[:2]] == [50000, 90000]
    assert (steps[2].arguments["amountCents"], steps[2].expected, steps[2].expected_reason) == (50000, "DENY", "default_deny")
    assert (steps[3].arguments["amountCents"], steps[3].expected) == (90000, "ALLOW")


def test_other_amount_stays_within_limit_and_differs():
    # 上限を小さくしても、「違う額」は上限以下で、承認額と異なる。
    for limit in (100000, 60000, 30000):
        steps = by_id(scenarios.build(True, limit))["2-7"].steps
        approved, other = steps[0].arguments["approvedAmountCents"], steps[1].arguments["amountCents"]
        assert other != approved and 1 <= other <= limit


def test_allowed_payment_amount_equals_latest_approved_amount():
    # 許可を見込む支払いは、同じ請求の直前の承認（approved=true）と同じ額にする。
    for scenario in scenarios.build(True, 100000, window_seconds=10):
        latest = {}
        for step in scenario.steps:
            claim = step.arguments["claimId"]
            if step.tool == "approve_claim" and step.expected == "ALLOW":
                latest[(step.session, claim)] = step.arguments if step.arguments["approved"] else None
            if step.tool == "disburse_payment" and step.expected == "ALLOW":
                approval = latest[(step.session, claim)]
                assert approval["approvedAmountCents"] == step.arguments["amountCents"], scenario.scenario_id
