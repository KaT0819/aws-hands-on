# 公開の料金表（CSV）の読み取りと、段階ごとの計算の試験。
from decimal import Decimal

import pytest

from cost_gate.pricelist import Tier, find_tiers, read_rows, tiered_cost

# 実際のファイルと同じ形: 先頭の 5 行は説明で、6 行目が列の名前。
CSV = '''"FormatVersion","v1.0"
"Disclaimer","This pricing list is for informational purposes only."
"Publication Date","2026-12-14T23:07:44Z"
"Version","20261214"
"OfferCode","AmazonS3"
"SKU","TermType","StartingRange","EndingRange","Unit","PricePerUnit","PriceDescription","usageType","operation"
"B","OnDemand","51200","Inf","GB-Mo","0.0220000000","next, tier","USW2-TimedStorage-ByteHrs",""
"B","OnDemand","0","51200","GB-Mo","0.0230000000","first tier","USW2-TimedStorage-ByteHrs",""
"C","Reserved","0","Inf","GB-Mo","0.0100000000","reserved","USW2-TimedStorage-ByteHrs",""
"D","OnDemand","0","Inf","GB","0.0000000000","out","USW2-DataTransfer-Out-Bytes",""
"E","OnDemand","0","Inf","GB","0.0033000000","mrap","USW2-DataTransfer-Out-Bytes","MRAP-Dtransfer"
"F","OnDemand","0","Inf","GB","1","x","USW2-Twice",""
"G","OnDemand","0","Inf","GB","2","y","USW2-Twice",""
'''.splitlines(keepends=True)


def test_reads_on_demand_rows_that_contain_the_text():
    rows = list(read_rows(CSV, ["TimedStorage"]))
    assert [row["SKU"] for row in rows] == ["B", "B"]


def test_tiers_are_sorted_by_their_start():
    tiers = find_tiers(list(read_rows(CSV, ["TimedStorage"])), "USW2-TimedStorage-ByteHrs", "")
    assert tiers == [Tier(Decimal(0), Decimal("0.023"), "GB-Mo"), Tier(Decimal(51200), Decimal("0.022"), "GB-Mo")]


def test_operation_selects_the_price():
    rows = list(read_rows(CSV, ["DataTransfer"]))
    assert find_tiers(rows, "USW2-DataTransfer-Out-Bytes", "MRAP-Dtransfer")[0].price == Decimal("0.0033")


@pytest.mark.parametrize("usage_type", ["USW2-Nothing", "USW2-Twice"])
def test_missing_or_ambiguous_price_is_an_error(usage_type):
    # 単価が 1 つに決まらないときに、適当な行を選ばない。
    with pytest.raises(LookupError):
        find_tiers(list(read_rows(CSV, ["USW2"])), usage_type, "")


@pytest.mark.parametrize(("amount", "expected"), [("0", "0"), ("51200", "1177.6"), ("102400", "2304")])
def test_cost_is_added_up_tier_by_tier(amount, expected):
    tiers = [Tier(Decimal(0), Decimal("0.023"), "GB-Mo"), Tier(Decimal(51200), Decimal("0.022"), "GB-Mo")]
    assert tiered_cost(tiers, Decimal(amount)) == Decimal(expected)
