# 商品ページの関数のテスト。おすすめの関数の代わりに、決めた結果を順に返す偽物を使う。
import io
import json

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

import product_page
from product_page import (
    STRATEGIES,
    PageError,
    RecommendFailed,
    RecommendThrottled,
    RecommendTimedOut,
    fetch_recommendations,
    invoke_recommend,
    lambda_handler,
)


class FakeRecommend:
    """呼ばれるたびに、渡された結果を先頭から 1 つずつ返す（例外なら送出する）。"""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


ITEMS = ["P-201", "P-202"]


def fetch(strategy, *results):
    # 待ち時間は実際には待たず、秒数だけを記録する。
    waits = []
    recommend = FakeRecommend(*results)
    outcome = fetch_recommendations(recommend, STRATEGIES[strategy], sleep=waits.append)
    return outcome, recommend, waits


@pytest.mark.parametrize("name", ["none", "timeout", "retry", "fallback", "fallback-no-retry", "fallback-retry-errors"])
def test_every_strategy_returns_items_when_recommend_works(name):
    (items, attempts), recommend, waits = fetch(name, ITEMS)
    assert items == ITEMS
    assert [a["result"] for a in attempts] == ["ok"]
    assert recommend.calls == 1
    assert waits == []


@pytest.mark.parametrize("name", ["none", "timeout"])
def test_without_retry_or_fallback_one_failure_breaks_the_page(name):
    with pytest.raises(PageError) as caught:
        fetch(name, RecommendFailed("boom"))
    # 何回試して何が起きたかを、呼び出し元が読めるように残す。
    assert [a["result"] for a in caught.value.attempts] == ["error"]


def test_retry_succeeds_on_the_second_attempt():
    (items, attempts), recommend, waits = fetch("retry", RecommendFailed("boom"), ITEMS)
    assert items == ITEMS
    assert [a["result"] for a in attempts] == ["error", "ok"]
    assert recommend.calls == 2
    assert waits == [0.1]


def test_retry_gives_up_after_three_attempts():
    with pytest.raises(PageError) as caught:
        fetch("retry", *[RecommendTimedOut("slow")] * 3)
    assert [a["result"] for a in caught.value.attempts] == ["timeout"] * 3


def test_fallback_returns_none_after_three_attempts():
    (items, attempts), recommend, waits = fetch("fallback", *[RecommendTimedOut("slow")] * 3)
    assert items is None
    assert recommend.calls == 3
    # 再試行の間隔は、0.1 秒、0.2 秒と広げる。最後の失敗のあとは待たない。
    assert waits == [0.1, 0.2]


def test_fallback_without_retry_gives_up_after_one_attempt():
    (items, attempts), recommend, _ = fetch("fallback-no-retry", RecommendFailed("boom"))
    assert items is None
    assert recommend.calls == 1


def test_retry_errors_only_retries_a_quick_error():
    (items, attempts), recommend, waits = fetch("fallback-retry-errors", RecommendFailed("boom"), RecommendFailed("boom"), ITEMS)
    assert items == ITEMS
    assert recommend.calls == 3
    assert waits == [0.1, 0.2]


def test_retry_errors_only_gives_up_after_a_timeout():
    # 遅いときに再試行すると、待つ時間と、呼び出し先の同時実行が増えるだけになる。
    (items, attempts), recommend, waits = fetch("fallback-retry-errors", RecommendFailed("boom"), RecommendTimedOut("slow"))
    assert items is None
    assert [a["result"] for a in attempts] == ["error", "timeout"]
    assert waits == [0.1]


def test_throttling_is_recorded_separately():
    # スロットリングは障害の結果と区別する（起きた回は測り直すため）。
    (items, attempts), _, _ = fetch("fallback-no-retry", RecommendThrottled("429"))
    assert attempts[0]["result"] == "throttled"


def test_only_none_waits_without_a_limit():
    assert [name for name, s in STRATEGIES.items() if not s.bounded] == ["none"]


# ---------- おすすめの関数の呼び出し ----------


class FakeLambda:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.request = response, error, None

    def invoke(self, **kwargs):
        self.request = kwargs
        if self.error:
            raise self.error
        return self.response


def response(body, **extra):
    return {"StatusCode": 200, "Payload": io.BytesIO(json.dumps(body).encode()), **extra}


def test_invoke_recommend_returns_items():
    client = FakeLambda(response({"items": ITEMS}))
    assert invoke_recommend(client, "P-100") == ITEMS
    assert client.request["FunctionName"] == "recommend-for-test"
    assert json.loads(client.request["Payload"]) == {"productId": "P-100"}


def test_function_error_is_a_failure_even_though_http_status_is_200():
    # Lambda は、関数が失敗しても HTTP 200 を返す。FunctionError を見ないと、失敗に気づけない。
    client = FakeLambda(response({"errorMessage": "x"}, FunctionError="Unhandled"))
    with pytest.raises(RecommendFailed):
        invoke_recommend(client, "P-100")


def test_read_timeout_becomes_timed_out():
    client = FakeLambda(error=ReadTimeoutError(endpoint_url="https://example.com"))
    with pytest.raises(RecommendTimedOut):
        invoke_recommend(client, "P-100")


def test_too_many_requests_becomes_throttled():
    error = ClientError({"Error": {"Code": "TooManyRequestsException"}}, "Invoke")
    with pytest.raises(RecommendThrottled):
        invoke_recommend(FakeLambda(error=error), "P-100")


def test_other_client_errors_are_not_hidden():
    # 権限の不足などの設定の誤りは、おすすめの失敗として扱わない（代わりの表示で見えなくなるのを防ぐ）。
    error = ClientError({"Error": {"Code": "AccessDeniedException"}}, "Invoke")
    with pytest.raises(ClientError):
        invoke_recommend(FakeLambda(error=error), "P-100")


# ---------- ハンドラー ----------


def handle(monkeypatch, strategy, client):
    monkeypatch.setattr(product_page, "CLIENTS", {True: client, False: client})
    return lambda_handler({"productId": "P-100", "strategy": strategy}, None)


def test_page_with_recommendations(monkeypatch):
    page = handle(monkeypatch, "none", FakeLambda(response({"items": ITEMS})))
    assert page["product"]["id"] == "P-100"
    assert page["recommendations"] == ITEMS
    assert page["recommendationsShown"] is True


def test_page_without_recommendations(monkeypatch):
    error = ReadTimeoutError(endpoint_url="https://example.com")
    page = handle(monkeypatch, "fallback-no-retry", FakeLambda(error=error))
    # 商品の情報は表示し、おすすめの欄だけを空にする。
    assert page["product"]["id"] == "P-100"
    assert page["recommendations"] == []
    assert page["recommendationsShown"] is False


def test_page_error_message_is_json_with_attempts(monkeypatch):
    client = FakeLambda(response({"errorMessage": "x"}, FunctionError="Unhandled"))
    with pytest.raises(PageError) as caught:
        handle(monkeypatch, "timeout", client)
    # Lambda は例外の文字列を errorMessage に入れて返す。呼び出し元が読める形にしておく。
    assert json.loads(str(caught.value))["attempts"][0]["result"] == "error"


def test_unknown_strategy_is_rejected(monkeypatch):
    with pytest.raises(ValueError, match="strategy"):
        handle(monkeypatch, "nothing", FakeLambda())


# ---------- 10 秒単位のエラーのメトリクス ----------


def metric_lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]


def test_no_metric_is_written_by_default(monkeypatch, capsys):
    handle(monkeypatch, "none", FakeLambda(response({"items": ITEMS})))
    assert metric_lines(capsys) == []


def test_error_metric_is_one_on_failure_and_zero_on_success(monkeypatch, capsys):
    monkeypatch.setattr(product_page, "ERROR_METRIC_NAMESPACE", "test-namespace")
    handle(monkeypatch, "none", FakeLambda(response({"items": ITEMS})))
    with pytest.raises(PageError):
        handle(monkeypatch, "none", FakeLambda(response({}, FunctionError="Unhandled")))
    success, failure = metric_lines(capsys)
    assert (success["PageErrors"], failure["PageErrors"]) == (0, 1)
    # StorageResolution が 1 のときだけ、1 分より細かい単位で集計できる。
    [definition] = failure["_aws"]["CloudWatchMetrics"]
    assert definition["Namespace"] == "test-namespace"
    assert definition["Metrics"] == [{"Name": "PageErrors", "Unit": "Count", "StorageResolution": 1}]
    # ディメンションを付けず、カスタムメトリクスを 1 つだけにする。
    assert definition["Dimensions"] == [[]]
    # 時刻は UNIX 時間のミリ秒で書く。
    assert failure["_aws"]["Timestamp"] > 1_700_000_000_000


def test_fallback_page_is_not_counted_as_an_error(monkeypatch, capsys):
    monkeypatch.setattr(product_page, "ERROR_METRIC_NAMESPACE", "test-namespace")
    handle(monkeypatch, "fallback-no-retry", FakeLambda(response({}, FunctionError="Unhandled")))
    assert [line["PageErrors"] for line in metric_lines(capsys)] == [0]
