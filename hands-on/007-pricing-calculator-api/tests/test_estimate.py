# 見積もりの API への要求と、応答の読み取りの試験。API の応答は Stubber で差し替える。
from decimal import Decimal

import boto3
import pytest
from botocore.stub import Stubber

from cost_gate.estimate import estimate
from cost_gate.mapping import UsageLine


def line(amount, service="AmazonEC2", usage_type="USW2-NatGateway-Hours", operation="NatGateway", unit="Hrs"):
    return UsageLine(("aws_nat_gateway.main",), "NAT の時間", service, usage_type, operation, unit, Decimal(amount))


def s3_storage(amount):
    return line(amount, "AmazonS3", "USW2-TimedStorage-ByteHrs", "", "GB-Mo")


class FakeApi:
    """実際の API で確かめた動きをまねる: 全量に、到達した段階の単価を 1 つだけ掛ける。"""

    def __init__(self, prices, units, drop=()):
        # prices は {項目名: [(段階の始まり, 単価), ...]}。
        self.prices, self.units, self.drop = prices, units, drop
        self.requests = []

    def get_usage_lines_estimated_cost(self, usage, rateType):
        self.requests.append((rateType, usage))
        items, errors = [], []
        for row in usage:
            name = {k: row[k] for k in ("key", "serviceCode", "usageType", "operation")}
            if row["usageType"] in self.drop:
                continue
            if row["usageType"] not in self.prices:
                errors.append(name | {"errorCode": "BAD_REQUEST", "errorMessage": "No matching usage found"})
                continue
            price = [p for start, p in self.prices[row["usageType"]] if row["amount"] >= start][-1]
            cost = {"usageAmount": row["amount"], "usageUnit": self.units[row["usageType"]],
                    "cost": row["amount"] * price, "currency": "USD"}
            items.append(name | {"estimatedCost": cost})
        total = sum(item["estimatedCost"]["cost"] for item in items)
        return {"rateType": rateType, "totalCost": total, "currency": "USD", "lineItems": items, "errors": errors}


NAT = {"USW2-NatGateway-Hours": [(0, 0.045)]}
S3 = {"USW2-TimedStorage-ByteHrs": [(0, 0.023), (51200, 0.022), (512000, 0.021)]}
UNITS = {"USW2-NatGateway-Hours": "Hrs", "USW2-TimedStorage-ByteHrs": "GB-Mo"}


def test_request_matches_the_api_definition():
    # Stubber は、要求と応答の形を boto3 の定義と照合する。
    client = boto3.client("bcm-pricing-calculator", region_name="us-east-1",
                          aws_access_key_id="dummy", aws_secret_access_key="dummy")
    row = {"key": "1", "serviceCode": "AmazonEC2", "usageType": "USW2-NatGateway-Hours", "operation": "NatGateway"}
    cost = {"usageAmount": 730.0, "usageUnit": "Hrs", "cost": 32.85, "currency": "USD"}
    with Stubber(client) as stub:
        stub.add_response(
            "get_usage_lines_estimated_cost",
            {"rateType": "BEFORE_DISCOUNTS", "totalCost": 32.85, "currency": "USD",
             "lineItems": [row | {"estimatedCost": cost}], "errors": []},
            {"rateType": "BEFORE_DISCOUNTS", "usage": [row | {"amount": 730.0}]},
        )
        result = estimate(client, [line(730)])
        stub.assert_no_pending_responses()
    assert result.total == Decimal("32.85")
    assert result.problems == []


def test_key_is_a_short_number_not_a_terraform_address():
    # key は英数字 10 文字まで。Terraform のアドレスは渡せない。
    api = FakeApi(NAT, UNITS)
    estimate(api, [line(1), line(2)])
    assert [row["key"] for row in api.requests[0][1]] == ["1", "2"]


def test_line_rejected_by_the_api_becomes_a_problem():
    # 応答は HTTP 200 で、合計は 0 になる。合計だけでは気づけない。
    result = estimate(FakeApi({}, UNITS), [line(730)])
    assert result.total == 0
    assert "No matching usage found" in result.problems[0].reason
    assert result.problems[0].name == "aws_nat_gateway.main"


def test_line_missing_from_the_response_becomes_a_problem():
    result = estimate(FakeApi(NAT, UNITS, drop=("USW2-NatGateway-Hours",)), [line(730)])
    assert len(result.problems) == 1


def test_unexpected_unit_becomes_a_problem():
    # 時間で計算されるつもりの量が、別の単位で計算されていたら止める。
    result = estimate(FakeApi(NAT, {"USW2-NatGateway-Hours": "GB"}), [line(730)])
    assert "GB" in result.problems[0].reason
    assert result.total == 0


def test_unexpected_currency_becomes_a_problem():
    class Yen(FakeApi):
        def get_usage_lines_estimated_cost(self, **request):
            response = super().get_usage_lines_estimated_cost(**request)
            response["lineItems"][0]["estimatedCost"]["currency"] = "JPY"
            return response

    assert len(estimate(Yen(NAT, UNITS), [line(730)]).problems) == 1


def test_failure_in_one_tier_drops_the_whole_item():
    # 1 つ目の段階だけを合計に入れると、安く見える。
    class SecondTierFails(FakeApi):
        def get_usage_lines_estimated_cost(self, **request):
            response = super().get_usage_lines_estimated_cost(**request)
            response["lineItems"] = response["lineItems"][:1]
            return response

    result = estimate(SecondTierFails(S3, UNITS), [s3_storage("102400")])
    assert result.total == 0
    assert len(result.problems) == 1


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("100", "2.3"),  # 1 つ目の段階の中
        ("51200", "1177.6"),  # ちょうど境目（API は 1 行で渡すと 1126.4 を返す）
        ("102400", "2304"),  # 100 TB（API は 1 行で渡すと 2252.8 を返す）
        ("600000", "13163.2"),  # 3 つ目の段階
    ],
)
def test_tiered_price_is_added_up_tier_by_tier(amount, expected):
    result = estimate(FakeApi(S3, UNITS), [s3_storage(amount)])
    assert result.total == pytest.approx(Decimal(expected), abs=Decimal("0.0001"))
    assert result.problems == []


def test_amount_within_the_first_tier_is_sent_as_is():
    api = FakeApi(S3, UNITS)
    estimate(api, [s3_storage("100")])
    assert [row["amount"] for row in api.requests[0][1]] == [100.0]


def test_more_than_500_lines_are_split_into_requests():
    api = FakeApi(NAT, UNITS)
    result = estimate(api, [line(1)] * 501)
    assert [len(usage) for _, usage in api.requests] == [500, 1]
    assert result.total == Decimal("22.545")


def test_only_public_prices_are_requested():
    # 契約の割引が入る種類（AFTER_DISCOUNTS など）は使わない。
    api = FakeApi(NAT, UNITS)
    estimate(api, [line(1)])
    assert {rate for rate, _ in api.requests} == {"BEFORE_DISCOUNTS"}


def test_no_lines_means_no_request():
    api = FakeApi(NAT, UNITS)
    assert estimate(api, []).total == 0
    assert api.requests == []


def test_tier_handling_can_be_turned_off_to_see_the_raw_answer():
    # 検算のスクリプトで、API に 1 行で渡したときの額を見るために使う。
    assert estimate(FakeApi(S3, UNITS), [s3_storage("102400")], tier_starts={}).total == pytest.approx(Decimal("2252.8"))
