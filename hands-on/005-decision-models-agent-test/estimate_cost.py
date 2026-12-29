"""API の判定役にかかる費用を、保存した会話から見積もる。API は呼ばない。

トークン数は、PC にある Strands Decider のトークナイザーで数える。試した返事があれば、API が返した数との差で直す。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    export HF_HOME="$HOME/.cache/aws-hands-on-005-hf"
    uv run python estimate_cost.py
"""

import argparse
import json
from pathlib import Path

from transformers import AutoTokenizer

from agent_test import api_run, compare, estimate, judges, questions, store, summary
from judge_replies import MODEL, REVISION


def main():
    parser = argparse.ArgumentParser(description="API の判定役の費用を見積もる")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--runs", nargs="+", default=["main", "fixed"], help="実行の名前")
    parser.add_argument("--exclude", nargs="+", default=[], metavar="実行/会話:往復", help="送らない返事")
    args = parser.parse_args()

    # モデルは読み込まず、文をトークンに分ける部分だけを使う。
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, local_files_only=True)
    items = api_run.exclude(store.load_runs(args.out, args.runs), args.exclude)
    items = compare.attach(items, args.out)
    body = []
    for name, model in judges.MODELS.items():
        asked = judges.for_gemini(questions.QUESTIONS) if name == "gemini" else questions.QUESTIONS
        # 1 回の要求には、会話と 6 つの質問の両方が入る。
        fixed = len(tokenizer.encode(json.dumps(asked, ensure_ascii=False), add_special_tokens=False))
        local = {compare.key(i): fixed + len(tokenizer.encode(
            questions.build_state(i["customer"], i["reply"]), add_special_tokens=False)) for i in items}
        # すでに判定した返事の、PC で数えた数と、API が返した数の組。
        pilot = [(local[compare.key(i)], i["judges"][name]["input_tokens"]) for i in items
                 if i["judges"].get(name, {}).get("input_tokens")]
        found = estimate.total(list(local.values()), model, pilot)
        body.append([model, len(items), len(pilot), fixed, found["tokens"], f"{found['usd']:.4f}"])
    header = ["モデル", "返事", "判定済み", "質問 6 つのトークン数", "入力の合計（見積もり）", "費用（USD）"]
    print("\n".join(summary.table(header, body)))


if __name__ == "__main__":
    main()
