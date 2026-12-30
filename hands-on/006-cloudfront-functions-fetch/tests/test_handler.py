# 契約を確認する Lambda の関数のテスト。DynamoDB の読み取りは差し替える。
import base64
import json

import pytest

VIEWER = "a" * 64


@pytest.fixture
def handler(monkeypatch):
    import handler as module

    module.calls = []
    monkeypatch.setattr(module, "ALLOW_FAULTS", False)
    return module


def stub_item(module, monkeypatch, item):
    # 読み取りの引数を記録し、決めた項目を返す。
    def fake(viewer):
        module.calls.append(viewer)
        return item

    monkeypatch.setattr(module, "read_contract", fake)


def event(body, path="/v1/check", method="POST", encoded=False):
    raw = body if isinstance(body, str) else json.dumps(body)
    if encoded:
        raw = base64.b64encode(raw.encode()).decode()
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "body": raw,
        "isBase64Encoded": encoded,
    }


@pytest.mark.parametrize(
    ("item", "allowed"),
    [
        ({"status": {"S": "active"}}, True),
        ({"status": {"S": "expired"}}, False),
        ({"status": {"S": "ACTIVE"}}, False),
        ({}, False),
        (None, False),
    ],
)
def test_allows_only_active_contract(handler, monkeypatch, item, allowed):
    stub_item(handler, monkeypatch, item)
    res = handler.lambda_handler(event({"viewer": VIEWER}), None)
    assert res["statusCode"] == 200
    assert json.loads(res["body"]) == {"allowed": allowed}
    assert handler.calls == [VIEWER]


def test_reads_base64_body(handler, monkeypatch):
    stub_item(handler, monkeypatch, {"status": {"S": "active"}})
    res = handler.lambda_handler(event({"viewer": VIEWER}, encoded=True), None)
    assert json.loads(res["body"]) == {"allowed": True}


@pytest.mark.parametrize("body", [{}, {"viewer": ""}, {"viewer": "short"}, {"viewer": 1}, {"viewer": "Z" * 64}, [], "x"])
def test_denies_invalid_viewer_without_reading(handler, monkeypatch, body):
    stub_item(handler, monkeypatch, {"status": {"S": "active"}})
    res = handler.lambda_handler(event(body), None)
    assert json.loads(res["body"]) == {"allowed": False}
    assert handler.calls == []


@pytest.mark.parametrize(("path", "method"), [("/", "POST"), ("/v1/check", "GET")])
def test_other_requests_are_not_found(handler, path, method):
    assert handler.lambda_handler(event({"viewer": VIEWER}, path, method), None)["statusCode"] == 404


def test_read_error_is_not_hidden(handler, monkeypatch):
    # DynamoDB を読めないときは、許可も拒否も返さず、エラーで終わる（関数の側で「確認できない」になる）。
    def fail(_viewer):
        raise RuntimeError("cannot read")

    monkeypatch.setattr(handler, "read_contract", fail)
    with pytest.raises(RuntimeError):
        handler.lambda_handler(event({"viewer": VIEWER}), None)


def test_faults_work_only_when_enabled(handler, monkeypatch):
    slept = []
    monkeypatch.setattr(handler.time, "sleep", slept.append)
    # 無効のときは、項目に fault があっても通常どおりに答える。
    stub_item(handler, monkeypatch, {"status": {"S": "active"}, "fault": {"S": "error"}})
    assert handler.lambda_handler(event({"viewer": VIEWER}), None)["statusCode"] == 200
    # 有効のときは、エラーか遅延を起こす。
    monkeypatch.setattr(handler, "ALLOW_FAULTS", True)
    with pytest.raises(RuntimeError):
        handler.lambda_handler(event({"viewer": VIEWER}), None)
    stub_item(handler, monkeypatch, {"status": {"S": "active"}, "fault": {"S": "slow"}})
    handler.lambda_handler(event({"viewer": VIEWER}), None)
    assert slept == [2]
