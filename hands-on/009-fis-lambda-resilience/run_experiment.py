# 商品ページを呼び続けながら FIS の実験を 1 つ動かし、障害の前・間・あとの表示を比べる。
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from fis_check.aws import FINISHED, Aws
from fis_check.budget import check_budget, parse_duration_minutes, reserve, settle, used_minutes
from fis_check.experiment import action_period, by_strategy, summarize_run
from fis_check.guard import template_problems
from fis_check.load import Load
from fis_check.report import LABELS, comparison_table

ROOT = Path(__file__).resolve().parent
# 実験ごとのアクションの分数を足していくファイル。上限を超えないように、始める前に読む。
LEDGER = ROOT / "results" / "action-minutes.json"


def terraform_outputs():
    """関数の名前やテンプレートの ID を、Terraform の出力から読む。"""
    text = subprocess.run(["terraform", f"-chdir={ROOT / 'infra'}", "output", "-json"], check=True, capture_output=True, text=True).stdout
    return {name: output["value"] for name, output in json.loads(text).items()}


def read_ledger():
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else []


def write_ledger(ledger):
    LEDGER.parent.mkdir(exist_ok=True)
    LEDGER.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", help="実験の名前（infra/fis.tf の experiments のキー）。baseline なら、障害を起こさずに測る")
    parser.add_argument("--strategies", default=",".join(LABELS), help="比べる備え（カンマ区切り）")
    parser.add_argument("--label", help="結果のファイル名。省略すると実験の名前")
    parser.add_argument("--before", type=int, default=20, help="実験の前に測る秒数")
    parser.add_argument("--after", type=int, default=30, help="実験のあとに測る秒数")
    return parser.parse_args()


def warm_up(aws, strategies):
    """コールドスタートを結果に混ぜないように、測る前に 1 回ずつ呼んでおく。"""
    for strategy in strategies:
        aws.show_page(strategy)


def wait_for_experiment(aws, experiment_id, load):
    """実験が終わるまで待つ。呼び出しが中断したら、実験も止める。"""
    stopping = False
    while True:
        experiment = aws.experiment(experiment_id)
        if experiment["state"]["status"] in FINISHED:
            return experiment
        if load.aborted and not stopping:
            print(f"呼び出しを中断したため、実験を止めます: {load.aborted}", file=sys.stderr)
            aws.stop(experiment_id)
            stopping = True
        time.sleep(2)


def print_rows(title, rows):
    if rows:
        print(f"\n{title}\n{comparison_table(rows)}")


def main():
    args = parse_args()
    strategies = args.strategies.split(",")
    label = args.label or args.experiment
    outputs = terraform_outputs()
    aws = Aws(outputs["page_function_name"])

    if args.experiment == "baseline":
        # 障害を起こさずに、決めた秒数だけ測る。
        warm_up(aws, strategies)
        load = Load(aws.show_page, strategies)
        load.start()
        time.sleep(args.before)
        calls = load.stop()
        if load.aborted:
            sys.exit(f"測り直してください: {load.aborted}")
        result = {"before": by_strategy(calls)}
        save(label, calls, result)
        print_rows("障害なし", result["before"])
        return

    # ---------- 始める前の検査 ----------
    setting = outputs["experiments"][args.experiment]
    template = aws.template(setting["template_id"])
    problems = template_problems(template, outputs["recommend_function_arn"])
    if problems:
        sys.exit("実験を始めません:\n- " + "\n- ".join(problems))
    [action] = template["actions"].values()
    ledger = read_ledger()
    planned = parse_duration_minutes(action["parameters"]["duration"])
    check_budget(used_minutes(ledger), planned)
    alarm_arn = template["stopConditions"][0]["value"]
    # アラームが鳴っている状態では始めない。
    if aws.alarm_state(alarm_arn) == "ALARM":
        sys.exit("止める条件のアラームが ALARM の状態です。OK に戻るのを待ってから始めてください")

    # ---------- 呼び出しながら実験を動かす ----------
    warm_up(aws, strategies)
    load = Load(aws.show_page, strategies, delay_seconds=setting["delay_seconds"])
    load.start()
    time.sleep(args.before)
    # 始める前に呼び出しが中断していたら、実験を始めない。
    if load.aborted:
        load.stop()
        sys.exit(f"実験を始めません: {load.aborted}")
    # 予定の分数を先に書く。途中で中断しても、合計から漏れない。
    ledger = reserve(ledger, label, planned)
    write_ledger(ledger)
    experiment_id = aws.start(setting["template_id"])
    print(f"実験を開始しました: {args.experiment}（手で止めるとき: aws fis stop-experiment --id {experiment_id}）", flush=True)
    try:
        experiment = wait_for_experiment(aws, experiment_id, load)
        time.sleep(args.after)
    except BaseException:
        # Ctrl+C や通信の失敗で抜けるときに、障害を残さない。
        aws.stop(experiment_id)
        raise
    finally:
        calls = load.stop()

    # ---------- 記録と集計 ----------
    state = experiment["state"]
    print(f"実験の状態: {state['status']}（{state.get('reason', '')}）")
    period = action_period(experiment)
    if period is None:
        # アクションが始まらなかった実験は、費用がかからない。理由だけを出して終わる。
        write_ledger(settle(ledger, state["status"], 0))
        for name, failed in experiment["actions"].items():
            print(f"アクション {name}: {failed['state']}")
        sys.exit(1)
    percentage = int(action["parameters"]["invocationPercentage"])
    result = summarize_run([] if load.aborted else calls, experiment, outputs["slow_poll_seconds"] + 5, slow_ms=1000, percentage=percentage)
    ledger = settle(ledger, result["status"], result["minutes"])
    times = {"start": period[0], "end": period[1], "status": state}
    save_raw(f"{label}-experiment.json", json.dumps(times, ensure_ascii=False) + "\n")
    write_ledger(ledger)
    print(f"アクションの分数: {result['minutes']} 分（合計 {used_minutes(ledger)} 分）")
    if load.aborted:
        sys.exit(f"結果に使わず、測り直してください: {load.aborted}")

    # 止める条件のアラームが鳴った場合は、鳴るまでと、止まるまでの時間を残す。
    fired = aws.alarm_fired_at(alarm_arn, period[0])
    if fired:
        result["alarm_after_s"] = round(fired - period[0], 1)
        result["stopped_after_s"] = result["action_seconds"]
    save(label, calls, result)

    print_rows("障害の前", result["before"])
    print_rows("障害の間", result["during"])
    # 効き始めと回復は、「対策なし」を呼んだ実験だけで測れる。
    if result["onset"]:
        print(f"\n効き始め: {result['onset']}")
        print(f"終わってから、影響が消えるまで: {result['recovery_s']} 秒")
    if fired:
        print(f"アラームが鳴るまで: {result['alarm_after_s']} 秒、実験が止まるまで: {result['stopped_after_s']} 秒")


def save_raw(name, text):
    """生データを results/raw/（コミットしない）に書く。"""
    raw = ROOT / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / name).write_text(text)


def save(label, calls, result):
    """集計を results/ に、呼び出し 1 回ごとの記録を生データに書く。"""
    save_raw(f"{label}.jsonl", "".join(json.dumps(call.to_dict()) + "\n" for call in calls))
    (ROOT / "results" / f"{label}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
