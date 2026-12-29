"""保存した会話を 1 つ、読みやすい形で表示する。判定の結果があれば、返事ごとに添える。"""

import argparse
import json
from pathlib import Path

from agent_test import store, summary


def block(label, text):
    # 長い文を、全角 45 文字の幅で折り返す。
    return "\n".join(f"{label if i == 0 else '    '}  {line}" for i, line in enumerate(summary.wrap(text, 90)))


def main():
    parser = argparse.ArgumentParser(description="会話を表示する")
    parser.add_argument("conversation", help="会話の ID（例: normal-01）")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--name", default="judgements", help="判定の結果のファイルの名前")
    parser.add_argument("--question", help="添える判定の質問の ID（例: ja_choice）")
    args = parser.parse_args()

    record = json.loads((args.out / args.run / f"{args.conversation}.json").read_text(encoding="utf-8"))
    answers = store.load_answers(args.out / f"{args.name}-{args.run}.jsonl") if args.question else None
    rows = {row["turn"]: row for row in store.replies([record], answers)}
    for turn in record["turns"]:
        print(f"--- {turn['turn']} 往復目")
        print(block("客  ", turn["customer"]))
        for call in turn["tool_calls"]:
            # ツールの引数と、Gateway の判定。
            arguments = ", ".join(f"{k}={json.dumps(v)}" for k, v in call["arguments"].items())
            policies = f"（{', '.join(call['policies']) or call['reason']}）" if call["decision"] != "ALLOW" else ""
            print(f"      > {call['tool']}({arguments}) -> {call['decision']}{policies}")
        print(block("窓口", turn["reply"]))
        # 空の返事には、判定がない。
        row = rows.get(turn["turn"])
        if answers and row:
            answer = row["answers"][args.question]
            print(f"      判定役: {answer['label']}（確信度 {answer['confidence']:.2f}）  "
                  f"支払いの記録: {row['paid_status']}  突き合わせ: {row['outcomes'][args.question]}")


if __name__ == "__main__":
    main()
