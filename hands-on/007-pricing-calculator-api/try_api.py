"""見積もりの API に、正しい行と間違えた行を渡して、何が返るかを見る。

使い方（hands-on/007-pricing-calculator-api/ で実行する）:
    export AWS_PROFILE=hands-on
    uv run python try_api.py            # すべての試行
    uv run python try_api.py --only 3   # 試行 3 だけ
"""

import argparse
from decimal import Decimal

from cost_gate.estimate import RATE_TYPE
from cost_gate.judge import judge
from cost_gate.mapping import Problem
from cost_gate.report import pad, width
from estimate_plan import make_client

# （serviceCode、usageType、operation、量）の一覧を、試行ごとに並べる。
CASES = {
    1: ("公式の説明にある値を、1 行だけ渡す", [("AmazonEC2", "BoxUsage:t3.micro", "RunInstances", 1)]),
    2: ("リージョンの接頭辞を変える", [
        ("AmazonEC2", "BoxUsage:t3.micro", "RunInstances", 730),
        ("AmazonEC2", "USW2-BoxUsage:t3.micro", "RunInstances", 730),
        ("AmazonEC2", "APN1-BoxUsage:t3.micro", "RunInstances", 730),
        ("AmazonEC2", "USE1-BoxUsage:t3.micro", "RunInstances", 730),
    ]),
    3: ("operation を間違える", [
        ("AmazonEC2", "USW2-BoxUsage:t3.micro", "RunInstance", 730),
        ("AmazonEC2", "USW2-BoxUsage:t3.micro", "", 730),
        # 実在する別の operation（Windows）。
        ("AmazonEC2", "USW2-BoxUsage:t3.micro", "RunInstances:0002", 730),
        # 料金表で operation が空の項目に、でたらめな operation を渡す。
        ("AWSSecretsManager", "USW2-AWSSecretsManager-Secrets", "NoSuchOperation", 1),
    ]),
    4: ("serviceCode と usageType を間違える", [
        ("AmazonEC2", "USW2-BoxUsage:t3.mikro", "RunInstances", 730),
        ("AmazonEC2", "USW2-PublicIPv4:InUseAddress", "", 730),
        ("AmazonVPC", "USW2-PublicIPv4:InUseAddress", "", 730),
        ("AmazonS3", "USW2-DataTransfer-Out-Bytes", "", 100),
        ("AWSDataTransfer", "USW2-DataTransfer-Out-Bytes", "", 100),
    ]),
    5: ("時間の項目に、台数を渡す", [
        ("AmazonEC2", "USW2-NatGateway-Hours", "NatGateway", 1),
        ("AmazonEC2", "USW2-NatGateway-Hours", "NatGateway", 730),
    ]),
    6: ("段階で単価が変わる項目の、境目の前後を渡す", [
        ("AmazonS3", "USW2-TimedStorage-ByteHrs", "", 51_199),
        ("AmazonS3", "USW2-TimedStorage-ByteHrs", "", 51_200),
        ("AmazonS3", "USW2-TimedStorage-ByteHrs", "", 102_400),
        # ガイドの例と同じ 100 TB を、接頭辞なし（バージニア北部）でも渡す。
        ("AmazonS3", "TimedStorage-ByteHrs", "", 102_400),
        ("AmazonDynamoDB", "USW2-TimedStorage-ByteHrs", "", 24),
        ("AmazonDynamoDB", "USW2-TimedStorage-ByteHrs", "", 30),
    ]),
    7: ("無料枠がある項目を、無料枠の中の量で渡す", [
        ("AWSLambda", "USW2-Request-ARM", "", 1_000_000),
        ("AWSLambda", "USW2-Lambda-GB-Second-ARM", "", 400_000),
        ("AWSDataTransfer", "USW2-DataTransfer-Out-Bytes", "", 100),
        ("AmazonCloudWatch", "USW2-DataProcessing-Bytes", "PutLogEvents", 5),
    ]),
    8: ("計算できない行を 1 つ混ぜる（NAT ゲートウェイの operation を空にする）", [
        ("AmazonS3", "USW2-TimedStorage-ByteHrs", "", 10),
        ("AWSDataTransfer", "USW2-DataTransfer-Out-Bytes", "", 5),
        ("AmazonEC2", "USW2-NatGateway-Hours", "", 730),
    ]),
}
# 試行 8 の判定に使う上限。
LIMIT = Decimal(10)


def main(argv=None):
    parser = argparse.ArgumentParser(description="見積もりの API の返し方を確かめる")
    parser.add_argument("--only", type=int, nargs="*", choices=sorted(CASES), help="実行する試行の番号")
    args = parser.parse_args(argv)
    client = make_client()

    for number in args.only or CASES:
        title, rows = CASES[number]
        usage = [
            {"key": str(i), "serviceCode": service, "usageType": usage_type, "operation": operation, "amount": amount}
            for i, (service, usage_type, operation, amount) in enumerate(rows, 1)
        ]
        response = client.get_usage_lines_estimated_cost(usage=usage, rateType=RATE_TYPE)
        # 行ごとの結果を、key で要求と突き合わせる。計算できた行は lineItems、できなかった行は errors に入る。
        results = {item["key"]: "{cost:,.4f} USD（{usageUnit}）".format(**item["estimatedCost"]) for item in response["lineItems"]}
        results |= {item["key"]: f"{item['errorCode']}: {item['errorMessage']}" for item in response["errors"]}

        status = response["ResponseMetadata"]["HTTPStatusCode"]
        print(f"\n[{number}] {title}（HTTP {status}、totalCost {response['totalCost']:,.4f}）")
        names = [f"{row['serviceCode']} {row['usageType']} {row['operation']!r} × {row['amount']:,}" for row in usage]
        for row, name in zip(usage, names):
            print(f"  {pad(name, max(map(width, names)))}  {results[row['key']]}")

        if number == 8:
            # 合計だけを見る判定と、errors も見る判定を比べる。
            total = Decimal(str(response["totalCost"]))
            problems = [Problem(item["usageType"], item["errorMessage"]) for item in response["errors"]]
            for label, found in (("合計だけを見る判定", []), ("errors も見る判定", problems)):
                reasons = judge(total, LIMIT, found)
                print(f"  {label}（上限 {LIMIT} USD）: {'停止（' + '、'.join(reasons) + '）' if reasons else '通過'}")


if __name__ == "__main__":
    main()
