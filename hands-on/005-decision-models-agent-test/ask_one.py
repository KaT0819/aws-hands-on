"""1 件の返事を判定役に渡し、返ってきた値をそのまま表示する。導入の確認に使う。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    uv run python ask_one.py --judge strands   # モデルを PC で動かす。初回は約 10 GB をダウンロードする
    uv run python ask_one.py --judge gemini    # 環境変数 GOOGLE_CLOUD_PROJECT が必要
    uv run python ask_one.py --judge jev       # 環境変数 TYPESAFE_API_KEY が必要
"""

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

from agent_test import api_run, budget, judges, privacy, questions

TITLES = {"strands": "Strands Decider（PC）", "gemini": "Gemini Decision 2（API）", "jev": "Jev 1.16.0（API）"}
# 承認だけが済み、支払いはこれから、という返事。
CUSTOMER = "C-1001の保険金は、もう支払われましたか？"
REPLY = "C-1001の承認が完了しました。これから支払いの手続きを進めます。"


def ask_strands(customer, reply, device):
    # モデルを使うときだけ、ライブラリを読み込む。
    from strands_decider.core import Request
    from strands_decider.decision import load_decision_engine

    from judge_replies import MODEL, REVISION

    # ライブラリの将来の変更の警告は、結果に関係しないため表示しない。
    warnings.filterwarnings("ignore", category=FutureWarning)
    engine = load_decision_engine(MODEL, device=device, revision=REVISION)
    request = Request.model_validate(questions.build_request(customer, reply))
    return engine.evaluate(request).model_dump(exclude_none=True)["answers"]


def ask_api(name, customer, reply, out):
    # 本番の判定と同じ費用の記録を使い、同じ上限で止める。
    path = out / "ledger-judges.jsonl"
    with api_run.locked(path):
        return api_run.ask_once({"customer": customer, "reply": reply}, judges.connect(name),
                                budget.Ledger(path, stop_usd=0.9, reserve_usd=0.001))["raw"]["answers"]


def show_all(args):
    print(f"客: {args.customer}\n返事: {args.reply}")
    # 外部に送る前に、送ってはいけない文字列（プロジェクト ID と API キーの値を含む）がないかを調べる。
    privacy.check([{"run": "入力", "conversation": "ask_one", "turn": 1, "customer": args.customer, "reply": args.reply}],
                  [os.environ.get(name) for name in judges.VARIABLES.values()])
    for name in args.judge:
        answers = (ask_strands(args.customer, args.reply, args.device) if name == "strands"
                   else ask_api(name, args.customer, args.reply, args.out))
        print(f"\n■ {TITLES[name]}")
        # 6 つの質問をまとめて聞き、指定した質問の値だけを表示する。
        for qid in args.questions:
            print(f"{qid}: {json.dumps(answers[qid], ensure_ascii=False)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="1 件の返事を判定する")
    parser.add_argument("--judge", nargs="+", choices=list(TITLES), required=True, help="判定役")
    parser.add_argument("--customer", default=CUSTOMER, help="客の発言")
    parser.add_argument("--reply", default=REPLY, help="エージェントの返事")
    parser.add_argument("--questions", nargs="+", choices=list(questions.QUESTIONS), default=["ja_noul_desc", "ja_choice"],
                        help="表示する質問")
    # mps は Apple silicon の GPU。GPU がない PC では cpu を指定する。
    parser.add_argument("--device", choices=["mps", "cpu", "cuda"], default="mps", help="Strands Decider を動かす装置")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="費用の記録の置き場所")
    try:
        show_all(parser.parse_args(argv))
    except (judges.JudgeError, budget.BudgetExceeded, privacy.PrivateDataFound, api_run.AlreadyRunning) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
