"""Terraform の計画から月額を見積もり、上限を超える変更と、計算できない項目がある変更を止める。

使い方（hands-on/007-pricing-calculator-api/ で実行する）:
    export AWS_PROFILE=hands-on
    uv run python estimate_plan.py --plan .plan/base.json --limit 10

終了コード: 0 は通過、1 は停止（上限を超えた、または計算できない項目がある）、2 は見積もりができなかった。
"""

import argparse
import json
import sys
import tomllib
from decimal import Decimal, InvalidOperation
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from cost_gate.estimate import estimate
from cost_gate.judge import judge
from cost_gate.mapping import classify
from cost_gate.plan import read_resources
from cost_gate.report import render


def make_client():
    # この API の送信先は、どのリージョンを指定しても us-east-1 の 1 か所。見積もりの対象のリージョンとは関係がない。
    return boto3.client("bcm-pricing-calculator", region_name="us-east-1")


def read_limit(text):
    # 負の数や NaN を受け取ると、比較の結果が意味を持たなくなる。
    try:
        limit = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("数で指定してください") from None
    if not limit.is_finite() or limit < 0:
        raise argparse.ArgumentTypeError("0 以上の数で指定してください")
    return limit


def main(argv=None):
    parser = argparse.ArgumentParser(description="Terraform の計画の月額を見積もり、上限と比べる")
    parser.add_argument("--plan", type=Path, required=True, help="terraform show -json の出力")
    parser.add_argument("--usage", type=Path, default=Path("usage.toml"), help="計画に含まれない使用量")
    parser.add_argument("--limit", type=read_limit, required=True, help="月額の上限（USD）")
    args = parser.parse_args(argv)

    try:
        resources = read_resources(json.loads(args.plan.read_text()))
        usage = tomllib.loads(args.usage.read_text(), parse_float=Decimal)
        # リソースを「計算する」「料金がかからない」「計算できない」に分ける。
        sorted_out = classify(resources, usage)
        result = estimate(make_client(), sorted_out.lines)
    except (OSError, ValueError, BotoCoreError, ClientError) as error:
        # 見積もりができなかった変更を、通過として扱わない。
        print(f"見積もりができませんでした: {error}", file=sys.stderr)
        return 2

    # 計画の時点で計算できないものと、API が計算できなかったものを、合わせて判定する。
    problems = sorted_out.uncounted + result.problems
    reasons = judge(result.total, args.limit, problems)
    print(render(result.rows, sorted_out.free, problems, result.total, args.limit, reasons))
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
