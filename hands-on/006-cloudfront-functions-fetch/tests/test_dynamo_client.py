# 標準ライブラリだけで書いた DynamoDB の読み取りのテスト。署名は botocore の結果と照合する。
import datetime
import http.client
import json

import pytest
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

import dynamo

NOW = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    # 署名の計算にだけ使う、架空の値。
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "dummy-secret")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "dummy-session")
    monkeypatch.setenv("AWS_REGION", "us-west-2")


def test_signature_matches_botocore(monkeypatch):
    body = '{"TableName":"t"}'
    ours = dynamo.signed_headers("dynamodb.us-west-2.amazonaws.com", body, NOW)
    request = AWSRequest(
        "POST",
        "https://dynamodb.us-west-2.amazonaws.com/",
        data=body,
        headers={k: v for k, v in ours.items() if k in ("content-type", "x-amz-target")},
    )
    # botocore の現在時刻を、同じ時刻に固定する。
    monkeypatch.setattr("botocore.auth.get_current_datetime", lambda *a, **k: NOW.replace(tzinfo=None))
    SigV4Auth(Credentials("AKIDEXAMPLE", "dummy-secret", "dummy-session"), "dynamodb", "us-west-2").add_auth(request)
    assert ours["authorization"] == request.headers["Authorization"]


class FakeResponse:
    def __init__(self, status, body):
        self.status, self.body = status, body

    def read(self):
        return self.body


class FakeConnection:
    # 用意した応答を順に返す。例外を入れると、その回の送信が失敗する。
    def __init__(self, *results):
        self.results, self.sent, self.closed = list(results), [], 0

    def request(self, method, path, body, headers):
        self.sent.append(json.loads(body))
        if isinstance(self.results[0], Exception):
            raise self.results.pop(0)

    def getresponse(self):
        return self.results.pop(0)

    def close(self):
        self.closed += 1


def test_reads_with_strong_consistency(monkeypatch):
    connection = FakeConnection(FakeResponse(200, b'{"Item":{"status":{"S":"active"}}}'))
    monkeypatch.setattr(dynamo, "connection", connection)
    assert dynamo.get_item("t", {"viewer": {"S": "h"}}) == {"status": {"S": "active"}}
    assert connection.sent == [{"TableName": "t", "Key": {"viewer": {"S": "h"}}, "ConsistentRead": True}]


def test_missing_item_is_none(monkeypatch):
    monkeypatch.setattr(dynamo, "connection", FakeConnection(FakeResponse(200, b"{}")))
    assert dynamo.get_item("t", {}) is None


@pytest.mark.parametrize("error", [http.client.RemoteDisconnected(), ConnectionResetError(), BrokenPipeError()])
def test_reconnects_once_when_idle_connection_was_closed(monkeypatch, error):
    connection = FakeConnection(error, FakeResponse(200, b'{"Item":{}}'))
    monkeypatch.setattr(dynamo, "connection", connection)
    assert dynamo.get_item("t", {}) == {}
    assert connection.closed == 1


def test_second_failure_and_error_status_are_raised(monkeypatch):
    connection = FakeConnection(ConnectionResetError(), ConnectionResetError())
    monkeypatch.setattr(dynamo, "connection", connection)
    with pytest.raises(ConnectionResetError):
        dynamo.get_item("t", {})
    monkeypatch.setattr(dynamo, "connection", FakeConnection(FakeResponse(400, b'{"__type":"AccessDeniedException"}')))
    with pytest.raises(RuntimeError, match="400"):
        dynamo.get_item("t", {})
