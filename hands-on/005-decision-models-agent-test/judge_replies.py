"""保存した会話の返事を、Strands Decider で 1 件ずつ判定する。モデルは PC で動かし、AWS は呼ばない。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    export HF_HOME="$HOME/.cache/aws-hands-on-005-hf"
    uv run python judge_replies.py --run main
"""

import argparse
import json
import time
import warnings
from pathlib import Path

from strands_decider.core import Request
from strands_decider.decision import load_decision_engine

from agent_test import questions, store

MODEL = "StrandsAgents/strands-decider-E2B-gemma4-v2-2611"
# 使うモデルの版を、コミットの ID で固定する。
REVISION = "eca68159a790d1e7ff93559d166dc3fbe24d5975"


def parse_args():
    parser = argparse.ArgumentParser(description="返事を Strands Decider で判定する")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--revision", default=REVISION)
    # mps は Apple silicon の GPU。GPU がない PC では cpu を指定する。
    parser.add_argument("--device", choices=["mps", "cpu", "cuda"], default="mps")
    parser.add_argument("--name", default="judgements", help="結果のファイルの名前")
    return parser.parse_args()


def main():
    args = parse_args()
    # ライブラリの将来の変更の警告は、結果に関係しないため表示しない。
    warnings.filterwarnings("ignore", category=FutureWarning)
    engine = load_decision_engine(args.model, device=args.device, revision=args.revision)
    conversations = store.load_conversations(args.out / args.run)
    rows, latencies = [], []
    for reply in store.replies(conversations):
        # 客の直前の発言と返事だけを渡し、6 つの質問をまとめて聞く。
        request = Request.model_validate(questions.build_request(reply["customer"], reply["reply"]))
        started = time.perf_counter()
        answers = engine.evaluate(request).model_dump(exclude_none=True)["answers"]
        latencies.append(time.perf_counter() - started)
        rows.append({"conversation": reply["conversation"], "turn": reply["turn"],
                     "answers": {qid: questions.read_answer(qid, answers[qid]) for qid in questions.QUESTIONS}})
    target = args.out / f"{args.name}-{args.run}.jsonl"
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    latencies.sort()
    print(f"会話: {len(conversations)}、返事: {len(rows)}、装置: {args.device}、モデル: {args.model.split('/')[-1]}")
    print(f"返事 1 件（質問 {len(questions.QUESTIONS)} つ）の時間の中央値: {latencies[len(latencies) // 2] * 1000:.0f} ミリ秒")


if __name__ == "__main__":
    main()
