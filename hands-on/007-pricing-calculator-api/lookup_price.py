"""公開の料金表から、項目名（usageType、operation）と単価を調べる。AWS の認証情報は要らない。

使い方（hands-on/007-pricing-calculator-api/ で実行する）:
    uv run python lookup_price.py AmazonVPC PublicIPv4
"""

import argparse
import sys
from itertools import groupby

from cost_gate.mapping import REGION
from cost_gate.pricelist import download


def main(argv=None):
    parser = argparse.ArgumentParser(description="公開の料金表から、項目名と単価を調べる")
    parser.add_argument("service", help="serviceCode（例: AmazonVPC、AmazonRDS）")
    parser.add_argument("word", help="usageType に含まれる文字（例: PublicIPv4）")
    parser.add_argument("--region", default=REGION)
    args = parser.parse_args(argv)

    rows = [row for row in download(args.service, args.region, [args.word]) if args.word in row["usageType"]]
    # 同じ商品の段階が続けて並ぶように、項目名、商品、段階の始まりの順に並べる。
    rows.sort(key=lambda row: (row["usageType"], row["operation"], row["SKU"], float(row["StartingRange"])))
    for (usage_type, operation), group in groupby(rows, key=lambda row: (row["usageType"], row["operation"])):
        print(f"{usage_type}  operation={operation!r}")
        for row in group:
            # 末尾の 0 を除いて、単価を読みやすくする。
            price = row["PricePerUnit"].rstrip("0").rstrip(".") or "0"
            print(f"    {row['StartingRange']} 〜 {row['EndingRange']} {row['Unit']}: {price} USD")
    if not rows:
        print("当てはまる項目がありません", file=sys.stderr)
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
