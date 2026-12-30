# 確認先の Lambda の初回の起動（コールドスタート）が、cf.fetch() の 1 秒に間に合うかを測る。
# 環境変数を 1 つ書き換えるたびに、Lambda は新しい実行環境を起動する。これを使って、毎回初回の起動にする。
import argparse
import time

import boto3

from report_gate import viewers
from report_gate.lambda_logs import reports
from report_gate.settings import required
from report_gate.stats import summarize
from report_gate.web import Session, classify


def main():
    parser = argparse.ArgumentParser(description="初回の起動の時間を測る")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--memory", type=int, help="測るあいだだけ、メモリの量（MB）を変える")
    args = parser.parse_args()
    function = required("CHECK_FUNCTION")
    region = required("AWS_REGION")
    client = boto3.client("lambda", region_name=region)
    original = client.get_function_configuration(FunctionName=function)
    environment, memory = original["Environment"]["Variables"], original["MemorySize"]
    token = viewers.load()["active"]
    started = int(time.time() * 1000)
    times, results = [], []

    def update(variables, size):
        client.update_function_configuration(
            FunctionName=function, MemorySize=size, Environment={"Variables": variables}
        )
        # 新しい設定が使われるようになるまで待つ。
        client.get_waiter("function_updated_v2").wait(FunctionName=function, WaiterConfig={"Delay": 1})

    try:
        for number in range(args.count):
            update({**environment, "COLD_START": str(number)}, args.memory or memory)
            session = Session(required("SITE_DOMAIN"))
            first, second = session.get("/fetch/report.html", token), session.get("/fetch/report.html", token)
            times.append(first.ms)
            results.append(first.status == 200)
            print(f"{number + 1:2}  1 回目: {first.status} {classify(first)} {first.ms:.0f} ms / 2 回目: {second.status} {second.ms:.0f} ms", flush=True)
    finally:
        # 測り終えたら、元の設定に戻す。
        update(environment, memory)

    s = summarize(times)
    print(f"メモリ {args.memory or memory} MB: 契約中の人に表示された回数 {sum(results)}/{len(results)}、中央値 {s['median']:.0f} ms、最大 {s['max']:.0f} ms")
    # ログが届くまで少し待ってから、Lambda の側の時間を読む。
    time.sleep(8)
    cold = [r for r in reports(boto3.client("logs", region_name=region), f"/aws/lambda/{function}", started) if r["init"]]
    if cold:
        init, run = summarize([r["init"] for r in cold]), summarize([r["duration"] for r in cold])
        print(f"Lambda のログ（{len(cold)} 回）: 起動 中央値 {init['median']:.0f} ms・最大 {init['max']:.0f} ms、実行 中央値 {run['median']:.0f} ms・最大 {run['max']:.0f} ms")


if __name__ == "__main__":
    main()
