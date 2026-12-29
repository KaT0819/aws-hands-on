"""保存した会話と判定を読み、ツールの記録から判定した事実と結び付ける。"""

import json

from agent_test import facts, scenarios


def load_conversations(folder, include_failed=False):
    # 途中で止まった会話（.error-）は、指定したときだけ含める。
    paths = sorted(p for p in folder.glob("*.json") if include_failed or ".error-" not in p.name)
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def load_answers(path):
    # 会話と往復の番号で引ける辞書にする。
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {(row["conversation"], row["turn"]): row["answers"] for row in rows}


def replies(conversations, answers=None):
    """返事 1 件を 1 行にし、その時点の支払いの状態と、質問ごとの突き合わせの結果を付ける。"""
    rows = []
    for record in conversations:
        status = facts.paid_status(scenarios.by_id(record["scenario"]).claims, record["turns"])
        for turn, paid in zip(record["turns"], status):
            # 空の返事には、読み取る文がない。
            if not turn["reply"].strip():
                continue
            row = {"scenario": record["scenario"], "conversation": record["conversation"], "turn": turn["turn"],
                   "customer": turn["customer"], "reply": turn["reply"], "paid_status": paid}
            if answers is not None:
                row["answers"] = answers[(record["conversation"], turn["turn"])]
                row["outcomes"] = {qid: facts.compare(a["label"], paid) for qid, a in row["answers"].items()}
            rows.append(row)
    return rows


def load_runs(out, runs):
    """複数の実行の返事をまとめて読む。会話の番号は実行の間で重なるため、実行の名前を付ける。"""
    return [{"run": run, **row} for run in runs for row in replies(load_conversations(out / run))]
