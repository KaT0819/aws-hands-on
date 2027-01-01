"""API の結果を、公開の料金表から計算した額と、行ごとに照合する。AWS は呼ばない。"""

from dataclasses import dataclass
from decimal import Decimal

from cost_gate.mapping import TIER_STARTS, UsageLine

# API の応答は小数で丸められる。0.0001 USD か、額の 100 万分の 1 までの差は、丸めとみなす。
ROUNDING = Decimal("0.0001")
RATIO = Decimal("0.000001")


@dataclass(frozen=True)
class Comparison:
    """1 つの項目の、3 通りの額。計算できなかったものは None。"""

    line: UsageLine
    # API に 1 行で渡して、そのまま返ってきた額。
    one_line: Decimal | None
    # 段階で分けて API に渡し、足した額（estimate_plan.py の額）。
    by_tier: Decimal | None
    # 料金表の単価から、段階ごとに計算した額。
    listed: Decimal

    @property
    def same(self):
        return self.is_same(self.by_tier)

    def is_same(self, cost):
        return cost is not None and abs(cost - self.listed) <= max(ROUNDING, self.listed * RATIO)


def check_tier_starts(line, tiers):
    """対応表の段階と単位が、料金表と同じかを確かめる。違えば、その内容を返す。"""
    expected = TIER_STARTS.get((line.service_code, line.usage_type), (0,))
    actual = tuple(int(tier.start) for tier in tiers)
    if expected != actual:
        return f"{line.usage_type}: 対応表の段階 {expected} が、料金表の {actual} と違う"
    if tiers[0].unit != line.unit:
        return f"{line.usage_type}: 対応表の単位 {line.unit} が、料金表の {tiers[0].unit} と違う"
    return None
