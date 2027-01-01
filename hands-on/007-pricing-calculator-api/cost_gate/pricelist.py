"""公開の料金表（認証なしで取得できる CSV）から単価を取り出し、月額を計算する。API の結果の検算に使う。"""

import csv
import io
import urllib.request
from dataclasses import dataclass
from decimal import Decimal

# サービスとリージョンごとの、最新の料金表。
URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{service}/current/{region}/index.csv"


@dataclass(frozen=True)
class Tier:
    """この量から先に適用される単価。"""

    start: Decimal
    price: Decimal
    unit: str


def read_rows(lines, words):
    # 先頭の 5 行は料金表の説明。「SKU」で始まる行に、列の名前がある。
    lines = iter(lines)
    header = next(line for line in lines if line.startswith('"SKU"'))
    columns = next(csv.reader([header]))
    # EC2 の料金表は 300 MB ある。必要な文字を含む行だけを、CSV として読む。
    wanted = (line for line in lines if any(word in line for word in words))
    for row in csv.DictReader(wanted, fieldnames=columns):
        # 予約や Savings Plans を除き、オンデマンドの料金だけを使う。
        if row["TermType"] == "OnDemand":
            yield row


def download(service, region, words):
    # 全体を保存せず、受け取りながら必要な行だけを残す。
    with urllib.request.urlopen(URL.format(service=service, region=region), timeout=60) as response:
        return list(read_rows(io.TextIOWrapper(response, "utf-8", newline=""), words))


def find_tiers(rows, usage_type, operation):
    found = [row for row in rows if row["usageType"] == usage_type and row["operation"] == operation]
    # 単価の候補がない、または複数の商品が当てはまるときは、選ばずにエラーにする。
    if len({row["SKU"] for row in found}) != 1:
        raise LookupError(f"{usage_type}（operation: {operation!r}）の単価が、料金表で 1 つに決まりません")
    tiers = [Tier(Decimal(row["StartingRange"]), Decimal(row["PricePerUnit"]), row["Unit"]) for row in found]
    return sorted(tiers, key=lambda tier: tier.start)


def tiered_cost(tiers, amount):
    # 段階ごとに、その段階に入る量と単価を掛けて足す。
    cost = Decimal(0)
    for tier, following in zip(tiers, [*tiers[1:], None]):
        end = amount if following is None else min(amount, following.start)
        cost += max(end - tier.start, Decimal(0)) * tier.price
    return cost
