# 実行結果の照合と、表の整形のテスト。
from temporal_check import judge, report, scenarios


def make_step(expected, reason, policy=None):
    return scenarios.Step(
        label="支払い",
        session="A",
        tool="disburse_payment",
        arguments={"claimId": "C-1001", "amountCents": 50000},
        expected=expected,
        expected_reason=reason,
        expected_policy=policy,
    )


def make_outcome(decision, reason, policies=()):
    return judge.Outcome(decision=decision, reason=reason, policy_names=list(policies), message="", tool_output=None)


def test_matches_when_decision_and_reason_agree():
    assert report.matches(make_step("DENY", "default_deny"), make_outcome("DENY", "default_deny"))


def test_mismatch_on_decision():
    assert not report.matches(make_step("DENY", "default_deny"), make_outcome("ALLOW", "tool_executed"))


def test_mismatch_on_reason():
    # 拒否でも、理由（既定の拒否か forbid か）が違えば不一致にする。
    assert not report.matches(make_step("DENY", "default_deny"), make_outcome("DENY", "forbid", ["x"]))


def test_mismatch_on_policy_name():
    step = make_step("DENY", "forbid", "forbid_disburse_after_payout")
    assert not report.matches(step, make_outcome("DENY", "forbid", ["forbid_disburse_over_limit"]))
    assert report.matches(step, make_outcome("DENY", "forbid", ["forbid_disburse_after_payout"]))


def test_describe_outcome():
    # 表に出す、判定の説明。
    assert report.describe(make_outcome("ALLOW", "tool_executed")) == "ALLOW"
    assert report.describe(make_outcome("DENY", "default_deny")) == "DENY（当てはまる permit なし）"
    assert report.describe(make_outcome("DENY", "forbid", ["forbid_x"])) == "DENY（forbid: forbid_x）"
    assert report.describe(make_outcome("ERROR", "session_required")) == "ERROR（session_required）"


def test_format_rows_and_summary():
    step = make_step("DENY", "default_deny")
    results = [
        report.StepResult(scenario_id="2-1", scenario_title="承認の前に支払う", step=step,
                          outcome=make_outcome("DENY", "default_deny"), http_status=200),
        report.StepResult(scenario_id="2-2", scenario_title="承認してから支払う", step=step,
                          outcome=make_outcome("ALLOW", "tool_executed"), http_status=200),
    ]
    text = report.format_results(results)
    # シナリオの見出し、ツール名と引数、判定、照合の結果が含まれる。
    assert "2-1. 承認の前に支払う" in text
    assert "disburse_payment(claimId=C-1001, amountCents=50000)" in text
    assert "DENY（当てはまる permit なし）" in text
    assert "見込みと違う" in text
    # 最後に、一致した件数を出す。
    assert report.summarize(results) == "見込みどおり: 1 / 2"
    assert report.all_matched(results) is False


def test_count_calls():
    # 費用の計算に使う、要求の件数。HTTP 400 で返った要求は、ポリシーの判定に進まなかったものとして数えない。
    step = make_step("ERROR", "invalid_request")
    results = [
        report.StepResult("5", "t", step, make_outcome("ERROR", "invalid_request"), 400),
        report.StepResult("5", "t", step, make_outcome("DENY", "default_deny"), 200),
    ]
    assert report.count_calls(results) == {"gateway_invocations": 2, "authorization_requests": 1}


def test_format_groups_scenarios_by_rule():
    # 決まりが変わるところで、決まりの見出しを 1 回だけ出す。
    step = make_step("DENY", "default_deny")
    deny = make_outcome("DENY", "default_deny")
    results = [
        report.StepResult("1-2", "上限を超える請求を承認する", step, deny, 200, rule_title="決まり 1: 見出し"),
        report.StepResult("1-2", "上限を超える請求を承認する", step, deny, 200, rule_title="決まり 1: 見出し"),
        report.StepResult("1-3", "上限を超える金額を支払う", step, deny, 200, rule_title="決まり 1: 見出し"),
        report.StepResult("2-1", "承認の前に支払う", step, deny, 200, rule_title="決まり 2: 見出し"),
    ]
    lines = report.format_results(results).splitlines()
    assert lines[0] == "■ 決まり 1: 見出し"
    assert lines.count("■ 決まり 1: 見出し") == 1
    # 決まりの見出しは、その決まりの最初のシナリオより前に出す。
    assert lines.index("■ 決まり 2: 見出し") < lines.index("2-1. 承認の前に支払う")
    assert lines.index("1-3. 上限を超える金額を支払う") < lines.index("■ 決まり 2: 見出し")


def test_summarize_by_rule():
    # 決まりごとに、見込みどおりだった件数を出す。
    step = make_step("DENY", "default_deny")
    results = [
        report.StepResult("1-2", "t", step, make_outcome("DENY", "default_deny"), 200, rule_title="決まり 1: 見出し"),
        report.StepResult("2-1", "t", step, make_outcome("DENY", "default_deny"), 200, rule_title="決まり 2: 見出し"),
        report.StepResult("2-2", "t", step, make_outcome("ALLOW", "tool_executed"), 200, rule_title="決まり 2: 見出し"),
    ]
    assert report.summarize_by_rule(results) == [
        "決まり 1: 見出し -> 見込みどおり: 1 / 1",
        "決まり 2: 見出し -> 見込みどおり: 1 / 2",
    ]
