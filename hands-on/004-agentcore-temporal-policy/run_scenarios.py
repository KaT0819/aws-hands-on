"""Gateway のツールを、決めた順に呼び、許可と拒否を見込みと照合する。

使い方（hands-on/004-agentcore-temporal-policy/ で実行する）:
    export AWS_PROFILE=hands-on AWS_REGION=us-west-2
    export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
    uv run python run_scenarios.py            # 3 つの決まりを、順にすべて確かめる
    uv run python run_scenarios.py --rule 1   # 決まり 1 だけを確かめる
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from temporal_check import cost, judge, mcp, report, scenarios
from temporal_check.client import GatewayClient

# 形式に合わない ID の例（アンダースコアは使えない）。
MALFORMED_SESSION_ID = "bad_session_id"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="時系列ポリシーの許可と拒否を確かめる")
    # 接続先とリージョンは、環境変数か引数で受け取る。
    parser.add_argument("--gateway-url", default=os.environ.get("GATEWAY_URL"), help="Gateway の MCP の URL")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-west-2"), help="リージョン")
    parser.add_argument("--target", default="InsuranceAPI", help="ターゲットの名前")
    # 1 回限りの forbid を作っていない状態で実行するときは off にする（見込みが変わる）。
    parser.add_argument("--one-time-forbid", choices=["on", "off"], default="on", help="1 回限りの forbid の有無")
    # infra の claim_limit_cents と同じ値にする（承認の permit と、支払いの forbid の両方が使う上限）。
    parser.add_argument("--limit-cents", type=int, default=100000, help="エージェントに処理させる請求の上限（セント）")
    # 前の呼び出しの response が履歴に記録されるのを待つ時間。
    parser.add_argument("--wait", type=float, default=1.0, help="呼び出しの間に待つ秒数")
    # 承認が有効な秒数（infra の approval_window を秒で書いた値）。指定すると、期限切れのシナリオ 2-9 を足す。
    parser.add_argument("--window-seconds", type=int, help="承認が有効な秒数。指定すると、期限切れを確かめる")
    # 決まりを選んで実行する（1: 上限、2: 承認の前提、3: 二重の支払い）。
    parser.add_argument("--rule", nargs="*", type=int, choices=sorted(scenarios.RULE_TITLES),
                        help="実行する決まりの番号（省略するとすべて）")
    parser.add_argument("--only", nargs="*", help="実行するシナリオの番号（例: 2-1。省略するとすべて）")
    # セッション A の ID を指定する（ポリシーの変更の前後で、同じセッションを使うため）。
    parser.add_argument("--session-id", help="セッション A に使う ID（省略すると、シナリオごとに新しく作る）")
    parser.add_argument("--verbose", action="store_true", help="応答の本文をそのまま表示する")
    parser.add_argument("--save", type=Path, help="応答の生データを保存する JSON のパス")
    args = parser.parse_args(argv)
    if not args.gateway_url:
        parser.error("--gateway-url か、環境変数 GATEWAY_URL を指定してください")
    return args


def resolve_session_id(name, session_ids, fixed_session_id):
    # ヘッダーなしと、形式に合わない ID は、そのまま対応する値を返す。
    if name == scenarios.NO_SESSION:
        return None
    if name == scenarios.MALFORMED_SESSION:
        return MALFORMED_SESSION_ID
    # 同じ呼び名（A、B）には、シナリオの中で同じ ID を使う。
    if name not in session_ids:
        session_ids[name] = fixed_session_id if (name == "A" and fixed_session_id) else mcp.new_session_id()
    return session_ids[name]


def run(args):
    client = GatewayClient(args.gateway_url, args.region)
    selected = scenarios.build(args.one_time_forbid == "on", args.limit_cents, args.window_seconds)
    # --rule と --only が指定されたら、そのシナリオだけを残す。一覧にない番号は、ここでエラーになる。
    selected = scenarios.select(selected, args.only, args.rule)

    results, raw = [], []
    for scenario in selected:
        # 表の見出しに出す、決まりの名前。
        rule_title = scenarios.rule_title(scenario.rule, args.limit_cents)
        # シナリオごとに、新しいセッション ID を使う（前のシナリオの履歴を引き継がないため）。
        session_ids = {}
        for step in scenario.steps:
            session_id = resolve_session_id(step.session, session_ids, args.session_id)
            # 承認の有効期限を確かめる手順では、呼ぶ前に、期限より長く待つ。
            time.sleep(step.wait_before)
            # ツールを呼び、応答を分類する。
            status, body = client.call_tool(args.target, step.tool, step.arguments, session_id)
            outcome = judge.classify(status, body)
            results.append(report.StepResult(scenario.scenario_id, scenario.title, step, outcome, status, rule_title))
            raw.append({"scenario": scenario.scenario_id, "label": step.label, "session_id": session_id,
                        "arguments": step.arguments, "http_status": status, "body": body})
            if args.verbose:
                print(f"--- {scenario.scenario_id} {step.label}: HTTP {status}\n{body}")
            # 応答が返ってから次を呼ぶ。response の記録を待つため、少し間を空ける。
            time.sleep(args.wait)
    return results, raw


def main(argv=None):
    args = parse_args(argv)
    try:
        results, raw = run(args)
    except ValueError as error:
        # 一覧にないシナリオの番号など、指定の誤り。ツールを呼ぶ前に、終了コード 2 で終わる。
        print(f"run_scenarios.py: error: {error}", file=sys.stderr)
        return 2

    # 結果の表と、見込みどおりだった件数を表示する。
    print(report.format_results(results))
    print()
    # 決まりごとの件数と、全体の件数を出す。
    for line in report.summarize_by_rule(results):
        print(line)
    print(report.summarize(results))

    # 呼び出しの件数から、この実行の費用を計算する。
    counts = report.count_calls(results)
    estimate = cost.estimate(**counts)
    print(f"呼び出し: {counts['gateway_invocations']} 件、認可の判定: {counts['authorization_requests']} 件、"
          f"費用の計算値: {estimate['total_usd']:.6f} USD")

    # 生データは、指定されたときだけ保存する（ARN などが含まれることがあるため、コミットしない場所に置く）。
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    # 見込みと違う結果があれば、終了コードを 1 にする。
    return 0 if report.all_matched(results) else 1


if __name__ == "__main__":
    sys.exit(main())
