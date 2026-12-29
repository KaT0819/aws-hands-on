"""人が正解を付けるための一覧（Markdown）と、番号と返事の対応表（JSON）を作る。

一覧には、判定役の答えとシナリオの名前を載せない。対応表は、正解が届いてから突き合わせるために別に保存する。
"""

import argparse
import json
from pathlib import Path

from agent_test import compare, sheet, store

# 3 つの判定役を比べるときの、主な質問。結果を見る前に決めた。
MAIN_QUESTION = "ja_noul_desc"


def write(out, name, chosen, fields, choices=sheet.CHOICES):
    # 一覧には返事だけを載せ、番号と返事の対応は別のファイルに保存する。
    (out / f"{name}.md").write_text(sheet.render(chosen, choices), encoding="utf-8")
    key = [{"number": n, **{k: item[k] for k in fields}} for n, item in enumerate(chosen, 1)]
    (out / f"{name}-key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")


def place(name):
    # 「実行の名前/会話:往復」を、3 つの値に分ける。
    run, rest = name.split("/")
    conversation, turn = rest.split(":")
    return run, conversation, int(turn)


def make_judges_sheet(args):
    """3 つの判定役の答えが割れた返事の一覧を作る。"""
    items = compare.attach(store.load_runs(args.out, ["main", "fixed"]), args.out)
    # すでに正解がある返事は選ばない。
    taken = [compare.key(entry) for name in ("sheet", "sheet-extra")
             for entry in json.loads((args.out / f"{name}-key.json").read_text(encoding="utf-8"))]
    chosen = sheet.judge_splits(items, taken, MAIN_QUESTION, [place(n) for n in args.require], args.limit, args.seed)
    write(args.out, "sheet-judges", chosen, ("run", "scenario", "conversation", "turn", "paid_status", "reason"),
          sheet.TOLD_CHOICES)
    (args.out / "sheet-judges-page.json").write_text(
        json.dumps(sheet.page_items(chosen), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"返事 {len(items)} 件から {len(chosen)} 件を選びました: {args.out / 'sheet-judges'}.md")


def main(argv=None):
    parser = argparse.ArgumentParser(description="正解を付けるための一覧を作る")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--per-scenario", type=int, default=3, help="シナリオごとの件数")
    parser.add_argument("--extra", action="store_true", help="判定役の答えが質問の間で割れた返事の一覧を作る")
    parser.add_argument("--seed", type=int, default=5, help="選ぶときの乱数の種")
    parser.add_argument("--judges", action="store_true", help="3 つの判定役の答えが割れた返事の一覧を作る")
    parser.add_argument("--require", nargs="+", default=[], metavar="実行/会話:往復", help="--judges で必ず入れる返事")
    parser.add_argument("--limit", type=int, default=25, help="--judges で選ぶ件数の上限")
    args = parser.parse_args(argv)
    if args.judges:
        return make_judges_sheet(args)

    # 乱数で選ぶときは、判定の結果を読み込まない（選び方に影響させないため）。
    conversations = store.load_conversations(args.out / args.run)
    items = store.replies(conversations)
    chosen = sheet.select(items, args.per_scenario, args.seed)
    name = "sheet"
    if args.extra:
        # 割れた返事を探すときだけ、判定の結果を読む。乱数で選んだ返事とは重ならないようにする。
        judged = store.replies(conversations, store.load_answers(args.out / f"judgements-{args.run}.jsonl"))
        chosen, name = sheet.split_replies(judged, chosen, args.seed), "sheet-extra"
    # 会話の番号は実行の間で同じため、どの実行の返事かも対応表に残す。
    chosen = [{**item, "run": args.run} for item in chosen]
    write(args.out, name, chosen, ("run", "scenario", "conversation", "turn", "paid_status"))
    print(f"返事 {len(items)} 件から {len(chosen)} 件を選びました: {args.out / name}.md")


if __name__ == "__main__":
    main()
