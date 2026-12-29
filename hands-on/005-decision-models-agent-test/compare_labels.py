"""人が付けた正解と、判定役の答えを比べて表示する。AWS もモデルも呼ばない。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python compare_labels.py sheet          # results/raw/sheet.md に記入した正解と比べる
    uv run python compare_labels.py sheet-extra    # 答えが割れた返事の一覧と比べる
"""

import argparse
import json
from pathlib import Path

from agent_test import labels, store, summary

# 間違いの向きの見出し。（人の正解、判定役の答え）の順。
MISTAKES = {("yes", "no"): "はい→いいえ", ("no", "yes"): "いいえ→はい",
            ("unclear", "yes"): "言えない→はい", ("unclear", "no"): "言えない→いいえ"}


def main():
    parser = argparse.ArgumentParser(description="人の正解と判定役の答えを比べる")
    parser.add_argument("sheet", choices=["sheet", "sheet-extra"], help="一覧の名前")
    parser.add_argument("--labels", type=Path, help="正解のファイル（省略すると、保存先の <一覧の名前>.md）")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--name", default="judgements", help="判定の結果のファイルの名前")
    args = parser.parse_args()

    # 一覧の番号から、会話と往復の番号を引く。
    key = json.loads((args.out / f"{args.sheet}-key.json").read_text(encoding="utf-8"))
    answers = store.load_answers(args.out / f"{args.name}-{args.run}.jsonl")
    rows = labels.join(labels.load(args.labels or args.out / f"{args.sheet}.md"), key, answers)
    results = {qid: labels.compare(rows, qid) for qid in rows[0]["answers"]}

    human = [row["human"] for row in rows]
    print(f"■ 人の正解（{args.sheet}、{len(rows)} 件）")
    print(f"はい {human.count('yes')}、いいえ {human.count('no')}、どちらとも言えない {human.count('unclear')}")
    print("\n■ 一致の数と、間違いの向き（人の正解→判定役の答え）")
    print("\n".join(summary.table(["質問", "一致", *MISTAKES.values()], [
        [qid, f"{r['match']} / {r['total']}", *(r["mistakes"].get(pair, 0) for pair in MISTAKES)]
        for qid, r in results.items()])))
    print("\n■ 確信度の範囲ごとの一致の数")
    names = [name for name, _ in labels.BANDS]
    print("\n".join(summary.table(["質問", *names], [
        [qid, *(f"{r['bands'][name][0]} / {r['bands'][name][1]}" for name in names)] for qid, r in results.items()])))


if __name__ == "__main__":
    main()
