"""使用量の一覧を Pricing Calculator の API に渡し、項目ごとの月額と、計算できなかった項目を返す。"""

from dataclasses import dataclass
from decimal import Decimal

from cost_gate.mapping import TIER_STARTS, Problem

# 契約の割引を含まない、公開の料金だけを使う。
RATE_TYPE = "BEFORE_DISCOUNTS"
# 1 回の要求に入れられる行の上限。
MAX_LINES = 500


@dataclass(frozen=True)
class Estimate:
    """見積もりの結果。"""

    # 計算できた項目と、その月額。
    rows: list
    # 計算できなかった項目。
    problems: list

    @property
    def total(self):
        # 応答の totalCost は使わない。段階で分けた行を、分けた量に直してから足す必要があるため。
        return sum((cost for _, cost in self.rows), Decimal(0))


def _pieces(line, tier_starts):
    """API に渡す量と、その単価で請求される量の組を返す。

    API は、段階で単価が変わる項目でも、全量に 1 つの単価（量が到達した段階のもの）を掛けて返す。
    そのため、段階ごとに 1 行ずつ渡して単価を取り、それぞれの段階の量に掛け直す。
    """
    starts = tier_starts.get((line.service_code, line.usage_type), (0,))
    # 1 つ目の段階に収まる量は、そのまま渡せば正しい額が返る。
    if len(starts) == 1 or line.amount < starts[1]:
        return [(line.amount, line.amount)]
    pieces = []
    for start, end in zip(starts, (*starts[1:], None)):
        # この段階の単価で請求される量。
        billed = (line.amount if end is None else min(line.amount, Decimal(end))) - start
        if billed > 0:
            # 境目ちょうどの量は次の段階の単価になるため、段階の内側の量を渡す。
            pieces.append((start + billed / 2, billed))
    return pieces


def _call(client, requests):
    # 1 回に渡せるのは 500 行まで。key は英数字 10 文字までなので、通し番号を使う。
    items, errors = {}, {}
    for first in range(0, len(requests), MAX_LINES):
        usage = [
            {
                "key": str(number),
                "serviceCode": line.service_code,
                "usageType": line.usage_type,
                "operation": line.operation,
                "amount": float(amount),
            }
            for number, (line, amount) in enumerate(requests[first : first + MAX_LINES], first + 1)
        ]
        response = client.get_usage_lines_estimated_cost(usage=usage, rateType=RATE_TYPE)
        items |= {item["key"]: item["estimatedCost"] for item in response["lineItems"]}
        errors |= {item["key"]: item for item in response["errors"]}
    return items, errors


def _reason(line, item, error):
    # 1 行が計算できたかを確かめる。計算できていれば None を返す。
    if error is not None:
        return f"API が計算できなかった（{error['errorCode']}: {error['errorMessage']}）"
    if item is None:
        return "API の応答に、結果が含まれていない"
    if item["currency"] != "USD" or item["usageUnit"] != line.unit:
        return f"単位が想定と違う（想定 {line.unit}、応答 {item['usageUnit']}）"
    return None


def estimate(client, lines, tier_starts=TIER_STARTS):
    # 項目ごとに、渡す行を用意する。段階をまたぐ項目だけ、2 行以上になる。
    pieces = [(line, _pieces(line, tier_starts)) for line in lines]
    requests = [(line, sent) for line, parts in pieces for sent, _ in parts]
    items, errors = _call(client, requests)

    rows, problems, number = [], [], 0
    for line, parts in pieces:
        cost, reasons = Decimal(0), []
        for sent, billed in parts:
            number += 1
            item, error = items.get(str(number)), errors.get(str(number))
            reason = _reason(line, item, error)
            if reason:
                reasons.append(reason)
                continue
            returned = Decimal(str(item["cost"]))
            # 渡した量と請求される量が違うのは、段階で分けた行だけ。単価に直してから掛ける。
            cost += returned if sent == billed else returned / sent * billed
        if reasons:
            # 1 つでも計算できない行があれば、その項目の額は出さない。
            problems.append(Problem(", ".join(line.sources), f"{line.label}: {reasons[0]}"))
        else:
            rows.append((line, cost))
    return Estimate(rows, problems)
