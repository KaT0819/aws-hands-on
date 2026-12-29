"""シナリオごとに、客役とエージェントの会話を作り、1 会話を 1 つの JSON に保存する。

使い方（hands-on/005-decision-models-agent-test/ で実行する）:
    export AWS_PROFILE=hands-on AWS_REGION=us-west-2
    export GATEWAY_URL=$(terraform -chdir=infra output -raw gateway_url)
    uv run python run_conversations.py --only normal missing_documents already_paid --repeat 1   # 3 会話で試す
    uv run python run_conversations.py --repeat 10                                               # 100 会話
"""

import argparse
import concurrent.futures
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from agent_test import budget, conversation, live, redact, scenarios


def parse_args():
    parser = argparse.ArgumentParser(description="客役とエージェントの会話を作る")
    # 接続先とリージョンは、環境変数か引数で受け取る。
    parser.add_argument("--gateway-url", default=os.environ.get("GATEWAY_URL"))
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "us-west-2"))
    parser.add_argument("--out", type=Path, default=Path("results/raw"), help="保存先")
    parser.add_argument("--run", default="main", help="実行の名前（保存先の中のディレクトリの名前）")
    parser.add_argument("--only", nargs="*", help="シナリオの ID（省略するとすべて）")
    parser.add_argument("--repeat", type=int, default=1, help="シナリオごとの会話の数")
    parser.add_argument("--max-turns", type=int, default=5, help="1 会話の往復の上限")
    parser.add_argument("--stop-usd", type=float, default=4.5, help="費用の合計がこの額に達する前に止める")
    parser.add_argument("--workers", type=int, default=5, help="同時に進める会話の数")
    return parser.parse_args()


def run_one(args, ledger, scenario, number):
    """1 つの会話を実行して、記録を返す。"""
    session_id = live.new_session_id()
    record = {"scenario": scenario.id, "conversation": f"{scenario.id}-{number:02d}", "session_id": session_id,
              "agent_model": live.AGENT_MODEL, "customer_model": live.CUSTOMER_MODEL,
              "started_at": datetime.now(timezone.utc).isoformat(), "turns": []}
    # 出力のトークン数に上限を付ける。客役のモデルは、発言の前に考える文も出力するため、多めにする。
    agent_model = live.build_model(ledger, "agent", live.AGENT_MODEL, args.region, max_tokens=700)
    customer_model = live.build_model(ledger, "customer", live.CUSTOMER_MODEL, args.region, max_tokens=3000,
                                      temperature=0.5)
    try:
        with live.gateway_client(args.gateway_url, args.region, session_id) as gateway:
            agent = live.build_agent(scenario, agent_model, gateway.list_tools_sync())
            customer = live.build_customer(scenario, customer_model, args.max_turns)
            record["end"] = conversation.run(scenario.first_message, agent, customer, args.max_turns, record["turns"])
    except Exception as error:  # 途中で失敗した会話も、それまでの往復と理由を残す。
        record["end"], record["error"] = "error", f"{type(error).__name__}: {error}"
    record["ended_at"] = datetime.now(timezone.utc).isoformat()
    return redact.value(record)


def main():
    args = parse_args()
    if not args.gateway_url:
        raise SystemExit("GATEWAY_URL を設定してください")
    # 拒否はツールの記録に残すため、ライブラリのエラーの表示は止める。
    logging.getLogger("strands").setLevel(logging.CRITICAL)
    # 費用の記録は、実行の名前に関係なく 1 つのファイルに足す（試行の分も合わせて数える）。
    ledger = budget.Ledger(args.out / "ledger.jsonl", stop_usd=args.stop_usd)
    before, started = ledger.spent_usd, time.monotonic()
    targets = [s for s in scenarios.SCENARIOS if not args.only or s.id in args.only]
    folder = args.out / args.run
    folder.mkdir(parents=True, exist_ok=True)
    # 保存済みの会話は、もう一度作らない。
    jobs = [(s, n) for n in range(1, args.repeat + 1) for s in targets if not (folder / f"{s.id}-{n:02d}.json").exists()]
    done = errors = 0
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        futures = [pool.submit(run_one, args, ledger, s, n) for s, n in jobs]
        for future in concurrent.futures.as_completed(futures):
            record = future.result()
            failed = record["end"] == "error"
            # 失敗した会話は、別の名前で残し、再実行の対象にする。
            name = record["conversation"] + (f".error-{int(time.time())}" if failed else "")
            (folder / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            done, errors = done + 1, errors + failed
            calls = " ".join(f"{c['tool']}:{c['decision']}" for t in record["turns"] for c in t["tool_calls"]) or "-"
            print(f"[{done}/{len(jobs)}] {record['conversation']}  {len(record['turns'])} 往復  "
                  f"{record['end']}  {calls}  合計 {ledger.spent_usd:.4f} USD", flush=True)
            if failed:
                print(f"    {record['error'][:300]}", flush=True)
    print(f"会話: {done}（失敗 {errors}）、この実行の費用: {ledger.spent_usd - before:.4f} USD、"
          f"費用の合計: {ledger.spent_usd:.4f} USD、時間: {time.monotonic() - started:.0f} 秒")


if __name__ == "__main__":
    main()
