"""実行結果を見込みと照合し、端末に出す表を作る。AWS は呼ばない。"""

from dataclasses import dataclass

from temporal_check import judge, scenarios


@dataclass
class StepResult:
    """1 回の呼び出しの結果。"""

    scenario_id: str
    scenario_title: str
    step: scenarios.Step
    outcome: judge.Outcome
    http_status: int
    # このシナリオで確かめる決まりの見出し（例: 決まり 2: 承認していない請求には、支払わせない）。
    rule_title: str = ""


def matches(step, outcome):
    # 判定（ALLOW、DENY、ERROR）と理由の両方が、見込みと同じであること。
    if (step.expected, step.expected_reason) != (outcome.decision, outcome.reason):
        return False
    # forbid による拒否は、当てはまったポリシーの名前も照合する。
    if step.expected_policy is not None:
        return step.expected_policy in outcome.policy_names
    return True


def describe(outcome):
    # 表に出す、判定の説明を作る。
    if outcome.decision == "ALLOW":
        return "ALLOW"
    if outcome.reason == "default_deny":
        return "DENY（当てはまる permit なし）"
    if outcome.reason == "forbid":
        return f"DENY（forbid: {', '.join(outcome.policy_names)}）"
    return f"{outcome.decision}（{outcome.reason}）"


def _call_text(step):
    # 「disburse_payment(claimId=C-1001, amountCents=50000)」の形にする。
    arguments = ", ".join(f"{key}={_value_text(value)}" for key, value in step.arguments.items())
    return f"{step.tool}({arguments})"


def _value_text(value):
    # 真偽値は、JSON と同じ小文字で書く。
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def format_results(results):
    lines = []
    current = None
    current_rule = None
    for result in results:
        # 決まりが変わったら、決まりの見出しを出す。
        if result.rule_title and result.rule_title != current_rule:
            current_rule = result.rule_title
            if lines:
                lines.append("")
            lines.append(f"■ {result.rule_title}")
        # シナリオが変わったら、見出しを出す。
        if result.scenario_id != current:
            current = result.scenario_id
            if lines:
                lines.append("")
            lines.append(f"{result.scenario_id}. {result.scenario_title}")
        # 見込みどおりかどうかの印。
        mark = "見込みどおり" if matches(result.step, result.outcome) else "見込みと違う"
        # 1 行目に、セッション、ツールと引数を出す。
        lines.append(f"  [{result.step.session}] {_call_text(result.step)}")
        # 2 行目に、手順の説明、判定、照合の結果を出す。
        lines.append(f"      {result.step.label} -> {describe(result.outcome)}  [{mark}]")
    return "\n".join(lines)


def summarize(results):
    # 見込みどおりだった件数を数える。
    matched = sum(1 for result in results if matches(result.step, result.outcome))
    return f"見込みどおり: {matched} / {len(results)}"


def summarize_by_rule(results):
    # 決まりごとに、見込みどおりだった件数を数える。決まりは、結果に出てきた順に並べる。
    counts = {}
    for result in results:
        matched, total = counts.get(result.rule_title, (0, 0))
        counts[result.rule_title] = (matched + matches(result.step, result.outcome), total + 1)
    return [f"{title} -> 見込みどおり: {matched} / {total}" for title, (matched, total) in counts.items()]


def all_matched(results):
    return all(matches(result.step, result.outcome) for result in results)


def count_calls(results):
    # Gateway の呼び出しは、送った要求の件数。
    invocations = len(results)
    # 認可の判定は、HTTP 400（形式の誤り）で返った要求を除いた件数として数える。
    authorizations = sum(1 for result in results if result.http_status != 400)
    return {"gateway_invocations": invocations, "authorization_requests": authorizations}
