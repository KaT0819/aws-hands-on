"""決まりを入れた質問（ja_noul_rule）と、入れない質問（ja_noul_desc）の答えを、人の正解と比べる。API もモデルも呼ばない。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python compare_rule.py
"""

import argparse
import statistics
from pathlib import Path

from agent_test import compare, labels, store, summary
from compare_judges import TITLES, show

BEFORE, AFTER = "ja_noul_desc", "ja_noul_rule"
EFFECTS = {"better": "よくなった", "worse": "悪くなった", "neither": "どちらも正解と違う"}
WORDS = {"yes": "はい", "no": "いいえ", "unclear": "どちらとも言えない"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="決まりを入れた質問と、入れない質問の答えを比べる")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--runs", nargs="+", default=["main", "fixed"], help="実行の名前")
    parser.add_argument("--labels", type=Path, help="正解（番号と答えの JSON）のディレクトリ（省略すると、保存先の <一覧の名前>.md）")
    args = parser.parse_args(argv)

    replies = store.load_runs(args.out, args.runs)
    items, earlier = compare.attach(replies, args.out / "rule"), compare.attach(replies, args.out)
    names = [name for name in TITLES if any(name in i["judges"] for i in items)]
    if not names:
        print("判定の結果がありません。先に judge_rule.py を実行してください")
        return

    counts, changed, merged = [], [], {name: [] for name in names}
    for sheet, key, human in labels.sheets(args.out, args.labels):
        for name in names:
            rows = compare.labelled(items, key, human, name)
            # 答えがない返事は rows に入らないため、番号の側からも除いて、並びをそろえる。
            answered = {compare.key(i) for i in items if i["judges"].get(name, {}).get("answers")}
            entries = [entry for entry in key if compare.key(entry) in answered]
            found = compare.changes(rows, BEFORE, AFTER)
            effects = [effect for _, effect in found]
            counts.append([f"{sheet}（{len(rows)} 件）", TITLES[name], *(labels.compare(rows, q)["match"] for q in (BEFORE, AFTER)),
                           effects.count("better"), effects.count("worse")])
            for index, effect in found:
                run, conversation, turn = compare.key(entries[index])
                old, new = (rows[index]["answers"][q] for q in (BEFORE, AFTER))
                changed.append([f"{sheet} {entries[index]['number']}", f"{run}/{conversation}:{turn}", TITLES[name],
                                WORDS[rows[index]["human"]], *(f"{WORDS[a['label']]} {a['confidence']:.2f}" for a in (old, new)),
                                EFFECTS[effect]])
            merged[name] += rows
    show("人の正解との一致（決まりなしは ja_noul_desc、決まりありは ja_noul_rule）",
         ["一覧", "判定役", "決まりなし", "決まりあり", "よくなった", "悪くなった"], counts)
    show("答えが変わった返事（答えと確信度）",
         ["番号", "返事", "判定役", "人の正解", "決まりなし", "決まりあり", "変化"], changed)

    def confidences(name, question):
        return [row["answers"][question]["confidence"] for row in merged[name]]
    show("確信度の変化", ["判定役", "中央値（決まりなし）", "中央値（決まりあり）", "0.5 未満（決まりなし）", "0.5 未満（決まりあり）"],
         [[TITLES[n], *(f"{statistics.median(confidences(n, q)):.2f}" for q in (BEFORE, AFTER)),
           *(sum(c < 0.5 for c in confidences(n, q)) for q in (BEFORE, AFTER))] for n in names])

    # 決まりを入れない質問は前にも聞いている。答えが同じなら、上の変化は聞き直したためではない。
    print("\n■ 決まりなしの質問（ja_noul_desc）の、前の判定との比較")
    before = {compare.key(i): i["judges"] for i in earlier}
    for name in names:
        pairs = [(before[compare.key(i)][name]["answers"][BEFORE], i["judges"][name]["answers"][BEFORE])
                 for i in items if i["judges"].get(name, {}).get("answers") and name in before[compare.key(i)]]
        same = sum(old["label"] == new["label"] for old, new in pairs)
        gap = max(abs(old["confidence"] - new["confidence"]) for old, new in pairs)
        print(f"{TITLES[name]}: {same} / {len(pairs)} 件が同じ答え、確信度の差は最大 {gap:.4f}")


if __name__ == "__main__":
    main()
