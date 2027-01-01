"""注文を流しながら AppConfig の設定を公開し、戻るまでの時間と、影響を受けた人の数を測る。

使い方（hands-on/008-appconfig-gradual-rollout/ で実行する）:
    export AWS_PROFILE=hands-on AWS_REGION=us-west-2
    uv run python run_rollout.py orders                                    # 100 人分の注文を 1 回ずつ流す
    uv run python run_rollout.py deploy --to buggy --strategy all-at-once  # 一度に全員へ公開する
    uv run python run_rollout.py deploy --to buggy --strategy gradual      # 少しずつ公開する
    uv run python run_rollout.py compare results/raw/*.json                # 回ごとの結果を並べる
"""

import argparse
import json
import os
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

import boto3
from botocore.config import Config

from rollout import analyze, orders, report, sender, shop, watch

# 公開の状態とアラームを確かめる間隔（秒）。
WATCH_INTERVAL = 5


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="段階的な公開と自動の切り戻しを測る")
    commands = parser.add_subparsers(dest="command", required=True)

    # 公開はせず、注文だけを流す。
    only_orders = commands.add_parser("orders", help="注文だけを流す")
    only_orders.add_argument("--rounds", type=int, default=1, help="100 人が注文する回数")

    # 設定を公開し、終わるまで見張る。
    deploy = commands.add_parser("deploy", help="設定を公開する")
    deploy.add_argument("--to", choices=["off", "buggy", "fixed"], required=True, help="公開する設定の版")
    deploy.add_argument("--strategy", choices=["all-at-once", "gradual", "instant"], required=True, help="公開の戦略")
    deploy.add_argument("--no-orders", action="store_true", help="注文を流さずに公開する")
    deploy.add_argument("--warmup", type=float, default=90, help="公開の前に注文を流す秒数")
    deploy.add_argument("--tail", type=float, default=90, help="公開が終わったあとも注文を流す秒数")
    deploy.add_argument("--label", help="結果の表に出す、この回の名前")

    for command in (only_orders, deploy):
        # 人の ID を Agent に渡すかどうか。
        command.add_argument("--entity-id", choices=["on", "off"], default="on", help="Entity-Id を付けるか")
        # 付けると Entity-Id が「名前:人の ID」になり、先に新しい設定が届く人が変わる。
        command.add_argument("--rollout-name", help="Entity-Id の前に付ける、公開の名前")
        # 4 件を送る間隔。0.4 秒なら、1 人が約 10 秒ごとに 1 回注文する。
        command.add_argument("--interval", type=float, default=0.4, help="4 件ずつ送る間隔（秒）")
        command.add_argument("--save", type=Path, help="記録を保存する JSON のパス")

    # 保存した記録を読み、回ごとの結果を並べる。AWS は呼ばない。
    compare = commands.add_parser("compare", help="保存した記録を比べる")
    compare.add_argument("files", nargs="+", type=Path)
    return parser.parse_args(argv)


def connect():
    region = os.environ.get("AWS_REGION", "us-west-2")
    # 再試行をしない。スロットリングが起きたことを、隠さずに記録するため。
    config = Config(retries={"total_max_attempts": 1}, read_timeout=15,
                    max_pool_connections=sender.MAX_CONCURRENCY)
    return shop.Shop(shop.load_outputs(), boto3.client("lambda", region_name=region, config=config),
                     boto3.client("appconfig", region_name=region), boto3.client("cloudwatch", region_name=region))


def watch_deployment(target, args, rule, result):
    """別のスレッドで、公開を始め、終わるまで 5 秒ごとに状態を確かめる。"""
    try:
        if not args.no_orders:
            # いつもの注文が流れている状態を作ってから、公開を始める。
            time.sleep(args.warmup)
        result["started_at"] = time.time()
        number = target.start(args.to, args.strategy)
        print(f"公開 {number} を開始: {args.to} / {args.strategy}", flush=True)
        log = watch.ChangeLog()
        while rule.finished_at is None:
            state, percentage = target.deployment(number)
            offset = time.time() - result["started_at"]
            if log.add(offset, state, percentage, target.alarm_state()):
                # 変わったときだけ、1 行出す。
                _, state, percentage, alarm = log.rows[-1]
                print(f"  {report.clock(offset)}  {state} {percentage:.0f}%  アラーム: {alarm}", flush=True)
            rule.update(state, time.time())
            if rule.finished_at is None:
                time.sleep(WATCH_INTERVAL)
        result.update(number=number, watch=log.rows)
    except Exception as error:  # noqa: BLE001
        # このスレッドの失敗で注文が止まらなくなるのを防ぐため、止める印を付けてから伝える。
        result["error"] = error
        rule.finished_at = 0


def run_deploy(args):
    target = connect()
    users = orders.build_users()
    rule, result = watch.StopRule(args.tail), {}
    # daemon にして、注文の側がエラーで止まったときに、見張りだけが残らないようにする。
    watcher = threading.Thread(target=watch_deployment, args=(target, args, rule, result), daemon=True)
    watcher.start()
    records = []
    if not args.no_orders:
        # 公開が終わってから tail 秒たつまで、注文を流し続ける。
        records = sender.send_rounds(users, lambda user: target.order(user, args.entity_id == "on", args.rollout_name),
                                     interval=args.interval, should_stop=lambda: rule.should_stop(time.time()))
    watcher.join()
    if "error" in result:
        raise result["error"]
    # 公開の記録と、アラームの状態の変化を読む。
    data = {
        "label": args.label or f"{args.to} / {args.strategy}", "to": args.to, "strategy": args.strategy,
        "entity_id": args.entity_id, "rollout_name": args.rollout_name,
        "started_at": result["started_at"], "watch": result["watch"],
        "event_log": target.event_log(result["number"]), "alarm_history": target.alarm_history(result["started_at"]),
        "records": [asdict(record) for record in records],
    }
    return data


def print_deploy(data):
    started_at = data["started_at"]
    records = [sender.Record(**record) for record in data["records"]]
    events = analyze.events(data["event_log"], started_at)
    rollback_at = analyze.offset_of(events, "ROLLBACK_COMPLETED")
    print("\n公開の記録（公開の開始からの 分:秒）")
    print(report.format_events(events))
    print("\nアラームの状態の変化")
    print(report.format_alarm(data["alarm_history"], started_at))
    if records:
        print()
        print(report.format_impact(analyze.impact(records, started_at), orders.USER_COUNT))
        # 入れ替わりは、公開の開始から、設定が戻る前までの注文で数える。
        # 開始の前は前の公開の設定が Agent に残っていることがあり、戻ったあとは全員が古い計算に戻るため。
        until = None if rollback_at is None else started_at + rollback_at
        print(report.format_switches(analyze.switches(records, started_at, until), orders.USER_COUNT))


def run_orders(args):
    target = connect()
    started_at = time.time()
    records = sender.send_rounds(orders.build_users(),
                                 lambda user: target.order(user, args.entity_id == "on", args.rollout_name),
                                 rounds=args.rounds, interval=args.interval)
    print(report.format_impact(analyze.impact(records, started_at), orders.USER_COUNT))
    # エラーがあれば、種類ごとに 1 つずつ出す。
    for error in sorted({record.error for record in records if record.error}):
        print(f"  {error}")
    return {"label": "orders", "started_at": started_at, "records": [asdict(record) for record in records]}


def run_compare(files):
    rows = []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        # 公開を伴わない記録と、注文を流していない記録は、比べる対象にしない。
        if "event_log" not in data or not data["records"]:
            continue
        impact = analyze.impact([sender.Record(**record) for record in data["records"]], data["started_at"])
        rollback_at = analyze.offset_of(analyze.events(data["event_log"], data["started_at"]), "ROLLBACK_COMPLETED")
        rows.append((data["label"], impact, rollback_at))
    print(report.format_comparison(rows, orders.USER_COUNT))


def main(argv=None):
    args = parse_args(argv)
    if args.command == "compare":
        run_compare(args.files)
        return 0
    data = run_orders(args) if args.command == "orders" else run_deploy(args)
    if args.command == "deploy":
        print_deploy(data)
    if args.save:
        # 記録には ARN などが含まれることがあるため、コミットしない場所（results/raw/）に置く。
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
