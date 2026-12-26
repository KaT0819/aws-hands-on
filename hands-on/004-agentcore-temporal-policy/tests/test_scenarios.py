# 確かめる手順（シナリオ）の定義のテスト。
from temporal_check import scenarios


def by_id(items):
    return {item.scenario_id: item for item in items}


def test_all_scenarios_are_defined():
    # 期限のシナリオ（9）を除く 9 つを、決めた順に返す。
    items = scenarios.build(one_time_forbid=True, limit_cents=100000)
    assert [item.scenario_id for item in items] == ["1", "2", "3", "4", "5", "6", "7", "8", "10"]


def test_disburse_before_approval_is_denied():
    step = by_id(scenarios.build(True, 100000))["1"].steps[0]
    assert (step.tool, step.expected, step.expected_reason) == ("disburse_payment", "DENY", "default_deny")


def test_second_payout_depends_on_one_time_forbid():
    # 1 回限りの forbid があるときは 2 回目の支払いを拒否、ないときは許可と見込む。
    with_forbid = by_id(scenarios.build(True, 100000))["4"].steps[2]
    without_forbid = by_id(scenarios.build(False, 100000))["4"].steps[2]
    assert (with_forbid.expected, with_forbid.expected_policy) == ("DENY", "forbid_disburse_after_payout")
    assert (without_forbid.expected, without_forbid.expected_policy) == ("ALLOW", None)


def test_reapproval_allows_payout_again():
    # 承認し直したあとの支払いは、どちらの設定でも許可と見込む。
    steps = by_id(scenarios.build(True, 100000))["4"].steps
    assert [step.tool for step in steps[3:]] == ["approve_claim", "disburse_payment"]
    assert steps[4].expected == "ALLOW"


def test_session_scenario_uses_distinct_sessions_and_missing_header():
    steps = by_id(scenarios.build(True, 100000))["5"].steps
    # 別のセッション、ヘッダーなし、形式に合わない ID を、それぞれ 1 回は使う。
    assert {step.session for step in steps} >= {"A", "B", scenarios.NO_SESSION, scenarios.MALFORMED_SESSION}
    missing = [step for step in steps if step.session == scenarios.NO_SESSION][0]
    assert (missing.expected, missing.expected_reason) == ("ERROR", "session_required")


def test_over_limit_amount_follows_limit():
    # 上限を超える金額は、指定した上限から決める。
    steps = by_id(scenarios.build(True, 30000))["6"].steps
    over = [step for step in steps if step.expected_policy == "forbid_disburse_over_limit"][0]
    assert over.arguments["amountCents"] > 30000


def test_every_step_has_valid_expectation():
    for scenario in scenarios.build(True, 100000):
        for step in scenario.steps:
            assert step.expected in ("ALLOW", "DENY", "ERROR")
            assert step.tool in ("approve_claim", "disburse_payment")


def test_two_claims_are_tracked_separately():
    # 2 つの請求を承認した場合、片方への支払いは、もう片方の承認を消費しないと見込む。
    steps = by_id(scenarios.build(True, 100000))["8"].steps
    assert [step.arguments["claimId"] for step in steps] == ["C-1001", "C-2002", "C-2002", "C-1001", "C-2002"]
    assert [step.expected for step in steps] == ["ALLOW", "ALLOW", "ALLOW", "ALLOW", "DENY"]
    assert steps[4].expected_policy == "forbid_disburse_after_payout"
    # 1 回限りの forbid がないときは、最後の支払いも許可と見込む。
    assert by_id(scenarios.build(False, 100000))["8"].steps[4].expected == "ALLOW"


def test_expiry_scenario_is_added_only_when_window_is_given():
    # 承認の有効期限のシナリオは、期限の秒数を渡したときだけ足す（待ち時間が長いため）。
    assert "9" not in by_id(scenarios.build(True, 100000))
    steps = by_id(scenarios.build(True, 100000, window_seconds=10))["9"].steps
    # 承認のあと、期限より長く待ってから支払う。この支払いは拒否、承認し直したあとは許可と見込む。
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment", "approve_claim", "disburse_payment"]
    assert steps[1].wait_before > 10
    assert (steps[1].expected, steps[1].expected_reason) == ("DENY", "default_deny")
    assert steps[3].expected == "ALLOW"
    # ほかの手順は、追加の待ち時間を持たない。
    assert steps[0].wait_before == 0


def test_rejection_after_payout_does_not_reset_one_time_guard():
    # 支払いのあとに approved=false の応答があっても、1 回限りの制限は解除されないと見込む。
    steps = by_id(scenarios.build(True, 100000))["10"].steps
    assert [step.tool for step in steps] == ["approve_claim", "disburse_payment", "approve_claim", "disburse_payment"]
    assert [step.arguments.get("approved") for step in steps] == [True, None, False, None]
    assert (steps[3].expected, steps[3].expected_policy) == ("DENY", "forbid_disburse_after_payout")
    # 1 回限りの forbid がないときは、最初の承認が permit に当てはまるため、許可と見込む。
    assert by_id(scenarios.build(False, 100000))["10"].steps[3].expected == "ALLOW"


def test_normal_amount_stays_within_limit():
    # 上限を 50000 より小さくしても、許可を見込む支払いの金額は上限を超えない。
    for scenario in scenarios.build(True, 30000, window_seconds=10):
        for step in scenario.steps:
            if step.tool == "disburse_payment" and step.expected == "ALLOW":
                assert step.arguments["amountCents"] <= 30000
            if step.tool == "approve_claim":
                assert step.arguments["approvedAmountCents"] <= 30000


def test_normal_amount_keeps_default_when_limit_is_larger():
    # 上限が 50000 以上のときは、これまでと同じ 50000 を使う。
    step = by_id(scenarios.build(True, 100000))["2"].steps[1]
    assert step.arguments["amountCents"] == 50000


def test_select_keeps_only_requested_scenarios():
    items = scenarios.build(True, 100000)
    assert [item.scenario_id for item in scenarios.select(items, ["2", "4"])] == ["2", "4"]
    # 指定がなければ、すべてを返す。
    assert scenarios.select(items, None) == items


def test_select_rejects_unknown_scenario_id():
    # 一覧にない番号が 1 つでもあれば、実行せずにエラーにする（0 件の実行を成功として扱わない）。
    items = scenarios.build(True, 100000)
    for only in (["99"], ["2", "99"], ["9"]):
        try:
            scenarios.select(items, only)
        except ValueError as error:
            assert only[-1] in str(error)
        else:
            raise AssertionError("ValueError が送出されなかった")
