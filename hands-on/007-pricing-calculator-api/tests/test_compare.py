# API の結果と、料金表から計算した額の、行ごとの照合の試験。
from decimal import Decimal

import pytest
from conftest import ROOT

import compare_price_list
from cost_gate.compare import Comparison, check_tier_starts
from cost_gate.mapping import UsageLine
from cost_gate.pricelist import Tier
from test_cli import PRICES, UNITS
from test_estimate import FakeApi

S3 = UsageLine(("aws_s3_bucket.a",), "S3 の保存", "AmazonS3", "USW2-TimedStorage-ByteHrs", "", "GB-Mo", Decimal(102400))
TIERS = [
    Tier(Decimal(0), Decimal("0.023"), "GB-Mo"),
    Tier(Decimal(51200), Decimal("0.022"), "GB-Mo"),
    Tier(Decimal(512000), Decimal("0.021"), "GB-Mo"),
]


@pytest.mark.parametrize(
    ("cost", "same"),
    [("2304", True), ("2304.00001", True), ("2252.8", False), (None, False)],
)
def test_matches_only_within_rounding(cost, same):
    cost = None if cost is None else Decimal(cost)
    assert Comparison(S3, one_line=Decimal("2252.8"), by_tier=cost, listed=Decimal("2304")).same is same


def test_small_difference_in_a_small_cost_is_not_ignored():
    # 数セントの項目で、単価の取り違えを見落とさない。
    assert not Comparison(S3, None, Decimal("0.0200"), Decimal("0.0250")).same


def test_tier_starts_in_the_mapping_match_the_price_list():
    assert check_tier_starts(S3, TIERS) is None


def test_changed_tiers_are_reported():
    # 料金表の段階が変わったら、対応表の側も直す必要がある。
    assert "USW2-TimedStorage-ByteHrs" in check_tier_starts(S3, TIERS[:2])


def test_wrong_unit_is_reported():
    assert "Hrs" in check_tier_starts(S3, [Tier(tier.start, tier.price, "Hrs") for tier in TIERS])


@pytest.mark.parametrize(("plan", "code"), [("base", 0), ("unsupported", 1)])
def test_items_that_cannot_be_compared_are_listed(monkeypatch, capsys, plan, code):
    # 計算できない項目を除いたまま「すべて一致」と表示しない。
    monkeypatch.setattr(compare_price_list, "make_client", lambda: FakeApi(PRICES, UNITS))
    # 料金表の代わりに、API と同じ単価を返す。
    monkeypatch.setattr(compare_price_list, "fetch_tiers", lambda lines: [
        [Tier(Decimal(0), Decimal(str(PRICES[line.usage_type][0][1])), line.unit)] for line in lines])
    monkeypatch.setattr(compare_price_list, "check_tier_starts", lambda line, tiers: None)
    path = ROOT / "tests" / "fixtures" / f"plan-{plan}.json"
    assert compare_price_list.main(["--plan", str(path), "--usage", str(ROOT / "usage.toml")]) == code
    assert ("aws_kinesis_stream.events[0]" in capsys.readouterr().out) is (code == 1)
