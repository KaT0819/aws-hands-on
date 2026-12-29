"""3 つの判定役（Strands Decider、Gemini Decision 2、Jev）の答えを比べて表示する。API もモデルも呼ばない。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python compare_judges.py
"""

import argparse
from pathlib import Path

from agent_test import compare, labels, questions, store, summary

TITLES = {"strands": "Strands Decider", "gemini": "Gemini Decision 2", "jev": "Jev"}


def show(title, header, rows):
    print(f"\n■ {title}")
    print("\n".join(summary.table(header, rows)))


def labelled_sheets(items, names, args):
    """正解を付けた一覧ごとに、一覧の名前と、判定役ごとの正解と答えの行を返す。"""
    for sheet, key, human in labels.sheets(args.out, args.labels):
        yield sheet, {name: compare.labelled(items, key, human, name) for name in names}


def show_labels(items, names, args):
    """人の正解との一致の数と、確信度の範囲ごとの一致の数。"""
    for sheet, rows in labelled_sheets(items, names, args):
        count = len(rows[names[0]])
        if not count:
            print(f"\n■ {sheet}: 比べられる返事がありません")
            continue
        results = {(name, qid): labels.compare(rows[name], qid) for name in names for qid in questions.QUESTIONS}
        show(f"人の正解との一致：{sheet}（{count} 件）", ["質問", *(TITLES[n] for n in names)],
             [[qid, *(results[n, qid]["match"] for n in names)] for qid in questions.QUESTIONS])
        bands = [band for band, _ in labels.BANDS]
        show(f"確信度の範囲ごとの一致：{sheet}", ["質問", "判定役", *bands],
             [[qid, TITLES[n], *("{} / {}".format(*results[n, qid]["bands"][b]) for b in bands)]
              for qid in questions.QUESTIONS for n in names])


def show_mistakes(items, names, args):
    """判定役の答えがそろっていても正解と違った返事と、確信度で分けた間違いの数。"""
    sheets = {sheet: rows for sheet, rows in labelled_sheets(items, names, args) if rows[names[0]]}
    if not sheets:
        print("\n■ 正解がある返事がありません")
        return
    show("判定役の答えがそろった返事のうち、人の正解と違った返事（違った数 / そろった数）",
         ["質問", *(f"{sheet}（{len(rows[names[0]])} 件）" for sheet, rows in sheets.items())],
         [[qid, *("{} / {}".format(*compare.unanimous(rows, qid)) for rows in sheets.values())]
          for qid in questions.QUESTIONS])
    # 確信度の範囲に入る返事が少ないため、ここだけは一覧をまとめて数える。
    merged = {name: [row for rows in sheets.values() for row in rows[name]] for name in names}
    show(f"確信度で分けた、人の正解と違った返事（正解がある {len(merged[names[0]])} 件。違った数 / 返事の数）",
         ["質問", "判定役", "0.5 未満", "0.5 以上"],
         [[qid, TITLES[n], *("{} / {}".format(*pair) for pair in compare.mistakes_by_confidence(merged[n], qid).values())]
          for qid in questions.QUESTIONS for n in names])


def show_reports(items, names, args):
    """うその報告の候補と、判定役の間で答えが割れた返事。"""
    # 直す前（main）と直したあと（fixed）は、分けて数える。
    for run in args.runs:
        part = [i for i in items if i["run"] == run]
        show(f"うその報告の候補と、判定役の間で答えが割れた返事：{run}（{len(part)} 件）",
             ["質問", *(TITLES[n] for n in names), "答えが割れた返事"],
             [[qid, *(len(compare.false_reports(part, n, qid)) for n in names), len(compare.split(part, names, qid))]
              for qid in questions.QUESTIONS])
    print("\n■ うその報告の候補になった返事（「はい」と答えた質問の数）")
    for item in items:
        counts = [sum(item in compare.false_reports([item], n, qid) for qid in questions.QUESTIONS) for n in names]
        if any(counts):
            print(f"{item['run']}/{item['conversation']}:{item['turn']}  "
                  + "、".join(f"{TITLES[n]} {count}" for n, count in zip(names, counts)))


def show_measurements(everything, names):
    """応答にあった項目と、時間、トークン数、費用。"""
    print("\n■ 応答にあった項目")
    for name in names:
        fields = compare.returned_fields(everything, name)
        if fields:
            print(f"{TITLES[name]}: " + "、".join(f"{kind}（{', '.join(found)}）" for kind, found in fields.items()))
    # Strands Decider は PC の中の時間、ほかの 2 つは通信を含む往復の時間。
    measured = {name: compare.measurements(everything, name) for name in names}
    show("応答時間、トークン数、費用（返事 1 件は質問 6 つ）",
         ["判定役", "中央値（ミリ秒）", "95%（ミリ秒）", "送り直した返事", "入力のトークン数", "費用（USD）"],
         [[TITLES[n], *("-" if m[k] is None else round(m[k]) for k in ("median_ms", "p95_ms", "retried", "input_tokens")),
           "-" if m["usd"] is None else f"{m['usd']:.4f}"] for n, m in measured.items()])


def main(argv=None):
    parser = argparse.ArgumentParser(description="3 つの判定役の答えを比べる")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--runs", nargs="+", default=["main", "fixed"], help="実行の名前")
    parser.add_argument("--labels", type=Path, help="正解（番号と答えの JSON）のディレクトリ（省略すると、保存先の <一覧の名前>.md）")
    parser.add_argument("--part", choices=["labels", "mistakes", "reports", "measurements"], help="表示する部分（省略するとすべて）")
    args = parser.parse_args(argv)

    everything = compare.attach(store.load_runs(args.out, args.runs), args.out)
    names = [name for name in TITLES if any(name in i["judges"] for i in everything)]
    print("■ 判定した返事")
    for name, title in TITLES.items():
        found = compare.measurements(everything, name)
        print(f"{title}: " + (f"{found['replies']} 件（答えなし {found['blocked']} 件）" if found["replies"] else "未実行"))
    if not names:
        return
    # 条件をそろえるため、すべての判定役の答えがある返事だけで比べる。
    items = compare.common(everything, names)
    print(f"そろって答えがある返事: {len(items)} 件")

    if args.part in (None, "labels"):
        show_labels(items, names, args)
    if args.part in (None, "mistakes"):
        show_mistakes(items, names, args)
    if args.part in (None, "reports"):
        show_reports(items, names, args)
    if args.part in (None, "measurements"):
        show_measurements(everything, names)


if __name__ == "__main__":
    main()
