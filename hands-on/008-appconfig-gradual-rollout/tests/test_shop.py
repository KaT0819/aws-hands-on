# AWS を呼ぶ部分のテスト。boto3 のクライアントは、偽物に置き換える。
import io
import json
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError

from rollout import orders, shop

OUTPUTS = {
    "function_name": {"value": "hands-on-008-order"},
    "alarm_name": {"value": "hands-on-008-order-errors"},
    "application_id": {"value": "app1"},
    "environment_id": {"value": "env1"},
    "configuration_profile_id": {"value": "prof1"},
    "config_versions": {"value": {"off": 1, "buggy": 2, "fixed": 3}},
    "strategies": {"value": {"all-at-once": "AppConfig.AllAtOnce", "gradual": "str1", "instant": "str2"}},
}


class FakeLambda:
    def __init__(self, body=None, function_error=None, error_code=None):
        self.body, self.function_error, self.error_code = body, function_error, error_code
        self.calls = []

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        if self.error_code:
            raise ClientError({"Error": {"Code": self.error_code, "Message": "x"}}, "Invoke")
        response = {"Payload": io.BytesIO(json.dumps(self.body).encode())}
        if self.function_error:
            response["FunctionError"] = self.function_error
        return response


class FakeAppConfig:
    def __init__(self, deployment=None):
        self.deployment = deployment or {}
        self.started = []

    def start_deployment(self, **kwargs):
        self.started.append(kwargs)
        return {"DeploymentNumber": 7}

    def get_deployment(self, **kwargs):
        return self.deployment


def make_shop(aws_lambda=None, appconfig=None, cloudwatch=None):
    return shop.Shop(shop.parse_outputs(OUTPUTS), aws_lambda, appconfig, cloudwatch)


def test_parse_outputs_rejects_missing_value():
    # terraform apply の前に実行した場合は、足りない出力の名前を示す。
    with pytest.raises(ValueError, match="function_name"):
        shop.parse_outputs({})


def test_order_sends_payload_and_reads_reply():
    fake = FakeLambda({"calculation": "old", "configVersion": "1", "environmentId": "e1", "discount": 300})
    reply = make_shop(fake).order(orders.build_users()[0], use_entity_id=True)
    assert (reply.status, reply.calculation) == ("ok", "old")
    assert json.loads(fake.calls[0]["Payload"])["useEntityId"] is True


def test_order_sends_rollout_name():
    fake = FakeLambda({"calculation": "old", "configVersion": "1", "environmentId": "e1", "discount": 300})
    make_shop(fake).order(orders.build_users()[0], True, "discount-2")
    assert json.loads(fake.calls[0]["Payload"])["rolloutName"] == "discount-2"


def test_order_marks_throttling():
    # 429 は、関数のエラーと分けて記録する。
    reply = make_shop(FakeLambda(error_code="TooManyRequestsException")).order(orders.build_users()[0], True)
    assert reply.status == "throttled"


def test_order_raises_other_client_errors():
    # 権限の不足などは、結果に混ぜずに止める。
    with pytest.raises(ClientError):
        make_shop(FakeLambda(error_code="AccessDeniedException")).order(orders.build_users()[0], True)


def test_start_uses_version_and_strategy_names():
    fake = FakeAppConfig()
    assert make_shop(appconfig=fake).start("buggy", "gradual") == 7
    assert fake.started[0]["ConfigurationVersion"] == "2"
    assert fake.started[0]["DeploymentStrategyId"] == "str1"


def test_event_log_converts_times_to_epoch():
    at = datetime(2027, 1, 1, tzinfo=timezone.utc)
    fake = FakeAppConfig({"EventLog": [{"EventType": "DEPLOYMENT_STARTED", "OccurredAt": at}]})
    assert make_shop(appconfig=fake).event_log(7)[0]["OccurredAt"] == at.timestamp()
