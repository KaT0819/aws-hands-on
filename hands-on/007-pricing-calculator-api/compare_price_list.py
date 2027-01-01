"""API の見積もりを、公開の料金表から計算した額と、行ごとに比べる。

使い方（hands-on/007-pricing-calculator-api/ で実行する）:
    export AWS_PROFILE=hands-on
    uv run python compare_price_list.py --plan .plan/over-limit.json
    uv run python compare_price_list.py --plan .plan/base.json --usage usage-large.toml

終了コード: 0 はすべての行が一致、1 は違う行か、比べられない項目がある。
"""

import argparse
import json
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from cost_gate.compare import Comparison, check_tier_starts
from cost_gate.estimate import estimate
from cost_gate.mapping import REGION, classify
from cost_gate.plan import read_resources
from cost_gate.pricelist import download, find_tiers, tiered_cost
from cost_gate.report import pad, width
from estimate_plan import make_client


def fetch_tiers(lines):
    # サービスごとの料金表を、同時に取得する。EC2 は 300 MB あるため、必要な項目名の行だけを残す。
    words = {}
    for line in lines:
        words.setdefault(line.service_code, set()).add(line.usage_type)
    with ThreadPoolExecutor() as pool:
        rows = dict(zip(words, pool.map(lambda item: download(item[0], REGION, item[1]), words.items())))
    return [find_tiers(rows[line.service_code], line.usage_type, line.operation) for line in lines]


def show(cost):
    return "計算不可" if cost is None else f"{cost:,.4f}"


def main(argv=None):
    parser = argparse.ArgumentParser(description="API の見積もりを、公開の料金表と行ごとに比べる")
    parser.add_argument("--plan", type=Path, required=True, help="terraform show -json の出力")
    parser.add_argument("--usage", type=Path, default=Path("usage.toml"), help="計画に含まれない使用量")
    args = parser.parse_args(argv)

    usage = tomllib.loads(args.usage.read_text(), parse_float=Decimal)
    sorted_out = classify(read_resources(json.loads(args.plan.read_text())), usage)
    lines = sorted_out.lines
    client = make_client()
    # 段階で分けない場合と、分けた場合の両方を見る。
    one_line = dict(estimate(client, lines, tier_starts={}).rows)
    by_tier = dict(estimate(client, lines).rows)
    tiers = fetch_tiers(lines)
    results = [
        Comparison(line, one_line.get(line), by_tier.get(line), tiered_cost(found, line.amount))
        for line, found in zip(lines, tiers)
    ]

    table = [("項目", "1 か月の量", "API（1 行）", "API（段階で分割）", "料金表", "1 行", "分割")]
    for item in results:
        marks = ["一致" if item.is_same(cost) else "違う" for cost in (item.one_line, item.by_tier)]
        amount = f"{item.line.amount.normalize():,f} {item.line.unit}"
        table.append((item.line.label, amount, show(item.one_line), show(item.by_tier), show(item.listed), *marks))
    sizes = [max(width(row[column]) for row in table) for column in range(len(table[0]))]
    for row in table:
        print("  ".join(pad(cell, size) for cell, size in zip(row, sizes)).rstrip())

    # 対応表に書いた段階と単位が、今の料金表と同じかも確かめる。
    notes = [note for line, found in zip(lines, tiers) if (note := check_tier_starts(line, found))]
    print("\n対応表の段階と単位: " + ("料金表と一致" if not notes else "、".join(notes)))
    print(f"料金表と一致した行: 1 行で渡した場合 {sum(r.is_same(r.one_line) for r in results)}/{len(results)}、"
          f"段階で分けた場合 {sum(r.same for r in results)}/{len(results)}")
    # 計算できない項目は、表に出てこない。除いたまま「すべて一致」と読めないように、名前を出す。
    for problem in sorted_out.uncounted:
        print(f"比べていない項目: {problem.name}: {problem.reason}")
    return 0 if not notes and not sorted_out.uncounted and all(result.same for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
