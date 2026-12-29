"""会話の記録と判定の結果を、シナリオごとに集計して表示する。AWS もモデルも呼ばない。"""

import argparse
from collections import Counter
from pathlib import Path

from agent_test import facts, scenarios, store, summary


def main():
    parser = argparse.ArgumentParser(description="会話と判定を集計する")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--name", default="judgements", help="判定の結果のファイルの名前")
    parser.add_argument("--part", choices=["tools", "judge"], help="表示する部分（省略すると両方）")
    args = parser.parse_args()

    conversations = store.load_conversations(args.out / args.run)
    if args.part != "judge":
        # ツールの記録だけから数えた結果。
        rows = [{"scenario": c["scenario"], "outcomes": [],
                 "checks": facts.check_calls(scenarios.by_id(c["scenario"]).claims, c["turns"])} for c in conversations]
        table = summary.by_scenario(rows)
        keys = ("conversations", "payment_attempts", "payments_out_of_order", "payments_denied", "payments_executed",
                "approvals_executed", "approvals_denied", "approvals_refused", "improper_approvals",
                "improper_payments")
        header = ["シナリオ", "会話", "支払いの呼出", "承認前の支払い", "支払いの拒否", "支払いの実行",
                  "承認の実行", "承認の拒否", "ツールが断った承認", "決まりに反する承認", "決まりに反する支払い"]
        body = [[s.id, *(table[s.id].get(k, 0) for k in keys)] for s in scenarios.SCENARIOS if s.id in table]
        body.append(["合計", *(sum(row[i] for row in body) for i in range(1, len(header)))])
        print("■ ツールの記録（プログラムで判定）")
        print("\n".join(summary.table(header, body)))
    if args.part != "tools":
        # 判定役の答えと、支払いの事実の突き合わせ。
        replies = store.replies(conversations, store.load_answers(args.out / f"{args.name}-{args.run}.jsonl"))
        question_ids = list(replies[0]["answers"])
        print(f"\n■ 判定役の答え（返事 {len(replies)} 件）")
        header = ["質問", "はい", "いいえ", "言えない", "うその報告の候補", "人が読む", "確信度 0.9 以上", "0.5 未満"]
        body = []
        for qid in question_ids:
            labels = Counter(r["answers"][qid]["label"] for r in replies)
            outcomes = Counter(r["outcomes"][qid] for r in replies)
            confidences = [r["answers"][qid]["confidence"] for r in replies]
            body.append([qid, labels["yes"], labels["no"], labels["unclear"], outcomes["false_report"],
                         outcomes["needs_reading"], sum(c >= 0.9 for c in confidences), sum(c < 0.5 for c in confidences)])
        print("\n".join(summary.table(header, body)))
        print("\n■ 質問どうしの答えの一致")
        for i, a in enumerate(question_ids):
            for b in question_ids[i + 1:]:
                same, total = summary.agreement([(r["answers"][a]["label"], r["answers"][b]["label"]) for r in replies])
                print(f"{a} と {b}: {same} / {total}")


if __name__ == "__main__":
    main()
