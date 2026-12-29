"""Lambda のログから実行の回数を数え、会話の記録にある「許可された呼び出し」の数と照合する。"""

import argparse
import os
from datetime import datetime
from pathlib import Path

import boto3

from agent_test import store


def to_ms(text):
    return int(datetime.fromisoformat(text).timestamp() * 1000)


def main():
    parser = argparse.ArgumentParser(description="Lambda の実行の回数を照合する")
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="会話の保存先")
    parser.add_argument("--run", default="main", help="実行の名前")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-west-2"))
    parser.add_argument("--function-name", default="handson005-insurance-tools")
    args = parser.parse_args()

    # 途中で止まった会話も、止まるまでの呼び出しで Lambda を実行しているため、含めて数える。
    conversations = store.load_conversations(args.out / args.run, include_failed=True)
    calls = [call for c in conversations for turn in c["turns"] for call in turn["tool_calls"]]
    # 会話の開始から終了までのログだけを読む。
    start = min(to_ms(c["started_at"]) for c in conversations)
    end = max(to_ms(c["ended_at"]) for c in conversations) + 5000
    pages = boto3.client("logs", region_name=args.region).get_paginator("filter_log_events").paginate(
        logGroupName=f"/aws/lambda/{args.function_name}", startTime=start, endTime=end, filterPattern='"START RequestId"')
    executed = sum(len(page["events"]) for page in pages)
    allowed = sum(call["decision"] == "ALLOW" for call in calls)
    print(f"ツールの呼び出し: {len(calls)}、許可: {allowed}、拒否: {sum(c['decision'] == 'DENY' for c in calls)}、"
          f"エラー: {sum(c['decision'] == 'ERROR' for c in calls)}")
    print(f"Lambda の実行: {executed}（許可の数と{'一致' if executed == allowed else '不一致'}）")


if __name__ == "__main__":
    main()
