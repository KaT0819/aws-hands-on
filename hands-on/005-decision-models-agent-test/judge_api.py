"""保存した会話の返事を、Gemini Decision 2 か Jev の API で 1 件ずつ判定する。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python judge_api.py --judge gemini --dry-run   # 送信の前の検査だけを行う。API は呼ばない
    uv run python judge_api.py --judge gemini --pilot     # 3 件だけ送る
    uv run python judge_api.py --judge gemini             # 残りをすべて送る
"""

import argparse
import os
import statistics
import sys
from pathlib import Path

from agent_test import api_run, budget, judges, privacy, store

# Gemini と Jev を合わせた費用の上限（USD）。
LIMIT_USD = 1.0
# 1 件の費用の見込み（多めの額）。入力 1 万トークン分にあたる。
RESERVE_USD = 0.001


def parse_args(argv):
    parser = argparse.ArgumentParser(description="返事を API の判定役で判定する")
    parser.add_argument("--judge", choices=list(judges.MODELS), required=True, help="判定役")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--runs", nargs="+", default=["main", "fixed"], help="実行の名前")
    parser.add_argument("--exclude", nargs="+", default=[], metavar="実行/会話:往復", help="送らない返事")
    parser.add_argument("--stop-usd", type=float, default=0.9, help="Gemini と Jev の費用の合計が、この額に達する前に止める")
    parser.add_argument("--pilot", action="store_true", help="文の長さが最短、中央、最長の 3 件だけを送る")
    parser.add_argument("--dry-run", action="store_true", help="API を呼ばず、送信の前の検査だけを行う")
    args = parser.parse_args(argv)
    if not 0 < args.stop_usd <= LIMIT_USD:
        parser.error(f"--stop-usd は {LIMIT_USD} 以下にしてください")
    return args


def judge_all(args):
    items = api_run.exclude(store.load_runs(args.out, args.runs), args.exclude)
    # 試す件数にかかわらず、送る予定の返事をすべて検査する。環境変数の値が文に入っていないかも調べる。
    privacy.check(items, [os.environ.get(name) for name in judges.VARIABLES.values()])
    targets = api_run.pilot(items) if args.pilot else items
    todo = api_run.pending(targets, args.judge, args.out)
    print(f"判定役: {judges.MODELS[args.judge]}、送信する返事: {len(todo)} 件（判定済み {len(targets) - len(todo)} 件）")
    if args.dry_run:
        return
    ledger_path = args.out / "ledger-judges.jsonl"
    # 費用の記録は、ほかの実行が動いていないことを確かめてから読む。
    with api_run.locked(ledger_path):
        ledger = budget.Ledger(ledger_path, stop_usd=args.stop_usd, reserve_usd=RESERVE_USD)
        try:
            api_run.run(todo, judges.connect(args.judge), ledger, args.out)
        finally:
            # 途中で止まったときも、そこまでの費用を出す。
            print(f"費用の合計（Gemini と Jev）: {ledger.spent_usd:.6f} USD")
    rows = api_run.saved(targets, args.judge, args.out)
    print(f"返事 1 件（質問 6 つ）の往復の時間の中央値: {statistics.median(r['latency_ms'] for r in rows):.0f} ミリ秒")
    print(f"入力のトークン数: {sum(r['input_tokens'] or 0 for r in rows)}、答えがない返事: {sum(r['answers'] is None for r in rows)} 件")


def main(argv=None):
    try:
        judge_all(parse_args(argv))
    except (judges.JudgeError, budget.BudgetExceeded, privacy.PrivateDataFound, api_run.AlreadyRunning, ValueError) as error:
        # 呼び出しの経路は出さず、理由だけを出して終わる。
        sys.exit(str(error))


if __name__ == "__main__":
    main()
