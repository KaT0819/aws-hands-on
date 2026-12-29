"""人に示した決まりを入れた質問で、正解がある返事だけを判定する。決まりを入れない質問も、同じ要求で聞く。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python judge_rule.py --judge strands gemini jev --dry-run   # 件数と費用の見積もりだけを出す
    uv run python judge_rule.py --judge strands gemini jev
"""

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

from agent_test import api_run, budget, compare, judges, labels, privacy, questions, store


def load_strands(device):
    """Strands Decider を PC に読み込み、返事 1 件に答える関数を返す。"""
    # モデルを使うときだけ、ライブラリを読み込む。
    from strands_decider.core import Request
    from strands_decider.decision import load_decision_engine

    from judge_replies import MODEL, REVISION

    # ライブラリの将来の変更の警告は、結果に関係しないため表示しない。
    warnings.filterwarnings("ignore", category=FutureWarning)
    engine = load_decision_engine(MODEL, device=device, revision=REVISION)

    def answer(state, asked):
        request = Request.model_validate({"state": state, "questions": asked})
        return engine.evaluate(request).model_dump(exclude_none=True)["answers"]
    return answer


def judge_strands(items, out, device):
    todo = [i for i in items if "strands" not in i["judges"]]
    answer = load_strands(device) if todo else None
    for item in todo:
        answers = answer(questions.build_state(item["customer"], item["reply"]), questions.RULE_QUESTIONS)
        row = {"conversation": item["conversation"], "turn": item["turn"],
               "answers": {qid: judges.unify(answers[qid]) for qid in questions.RULE_QUESTIONS}}
        with (out / f"{compare.FILES['strands']}-{item['run']}.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(todo)


def judge_api(name, items, out, ledger_path):
    # 6 つの質問の判定と同じ費用の記録を使い、同じ上限で止める。
    with api_run.locked(ledger_path):
        ledger = budget.Ledger(ledger_path, stop_usd=0.9, reserve_usd=0.001)
        return api_run.run(items, judges.connect(name, asked=questions.RULE_QUESTIONS), ledger, out)


def estimate(items, name):
    # 前に 6 つの質問で送ったときの、実際のトークン数で計算する。今回は 2 つなので、これより少ない。
    tokens = sum(i["judges"][name]["input_tokens"] or 0 for i in items if name in i["judges"])
    return budget.cost_usd(judges.MODELS[name], tokens, 0)


def judge_all(args):
    wanted = {compare.key(entry) for _, key, _ in labels.sheets(args.out, args.labels) for entry in key}
    items = [i for i in store.load_runs(args.out, args.runs) if compare.key(i) in wanted]
    # 外部に送る前に、送ってはいけない文字列がないかを調べる。
    privacy.check(items, [os.environ.get(name) for name in judges.VARIABLES.values()])
    out = args.out / "rule"
    for name in args.judge:
        if args.dry_run:
            cost = 0 if name == "strands" else estimate(compare.attach(items, args.out), name)
            print(f"{name}: 正解がある返事 {len(items)} 件、費用は多くても {cost:.6f} USD")
            continue
        out.mkdir(exist_ok=True)
        count = (judge_strands(compare.attach(items, out), out, args.device) if name == "strands"
                 else judge_api(name, items, out, args.out / "ledger-judges.jsonl"))
        print(f"{name}: {count} 件を判定しました（正解がある返事 {len(items)} 件）")


def main(argv=None):
    parser = argparse.ArgumentParser(description="決まりを入れた質問で、正解がある返事を判定する")
    parser.add_argument("--judge", nargs="+", choices=list(compare.FILES), required=True, help="判定役")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--runs", nargs="+", default=["main", "fixed"], help="実行の名前")
    parser.add_argument("--labels", type=Path, help="正解（番号と答えの JSON）のディレクトリ（省略すると、保存先の <一覧の名前>.md）")
    # mps は Apple silicon の GPU。GPU がない PC では cpu を指定する。
    parser.add_argument("--device", choices=["mps", "cpu", "cuda"], default="mps", help="Strands Decider を動かす装置")
    parser.add_argument("--dry-run", action="store_true", help="判定せず、件数と費用の見積もりだけを出す")
    try:
        judge_all(parser.parse_args(argv))
    except (judges.JudgeError, budget.BudgetExceeded, privacy.PrivateDataFound, api_run.AlreadyRunning, ValueError) as error:
        # 呼び出しの経路は出さず、理由だけを出して終わる。
        sys.exit(str(error))


if __name__ == "__main__":
    main()
