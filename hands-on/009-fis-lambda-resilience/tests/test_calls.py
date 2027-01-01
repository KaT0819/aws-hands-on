# 商品ページの呼び出し 1 回の結果を読み取る処理のテスト。
import base64
import json

import pytest

from fis_check.calls import Call, call_from_response, log_duration_ms

LOG = (
    "START RequestId: 11111111-2222-3333-4444-aaaaaaaaaaaa Version: $LATEST\n"
    "END RequestId: 11111111-2222-3333-4444-aaaaaaaaaaaa\n"
    "REPORT RequestId: 11111111-2222-3333-4444-aaaaaaaaaaaa\tDuration: 2145.67 ms\t"
    "Billed Duration: 2500 ms\tMemory Size: 512 MB\tMax Memory Used: 90 MB\tInit Duration: 354.21 ms\t\n"
)


def encoded(text):
    return base64.b64encode(text.encode()).decode()


def test_duration_is_read_from_the_report_line():
    # Billed Duration や Init Duration ではなく、Duration を読む。
    assert log_duration_ms(encoded(LOG)) == 2145.67


def test_missing_report_line_is_an_error():
    with pytest.raises(ValueError, match="REPORT"):
        log_duration_ms(encoded("START RequestId: x\n"))


def make(payload, error=None):
    return call_from_response(
        strategy="retry", started_at=100.0, client_ms=300.0, log_result=encoded(LOG), function_error=error, payload=json.dumps(payload)
    )


def test_page_with_recommendations():
    call = make({"recommendationsShown": True, "attempts": [{"result": "ok", "ms": 110}]})
    assert call.ok and call.recommendations_shown and not call.throttled
    assert call.duration_ms == 2145.67
    assert call.results == ("ok",)


def test_page_shown_without_recommendations_is_a_success():
    call = make({"recommendationsShown": False, "attempts": [{"result": "timeout", "ms": 500}]})
    assert call.ok and not call.recommendations_shown
    assert call.timed_out


def test_page_error_keeps_the_attempts():
    message = json.dumps({"message": "recommendations unavailable", "attempts": [{"result": "error", "ms": 5}] * 3})
    call = make({"errorType": "PageError", "errorMessage": message}, error="Unhandled")
    assert not call.ok
    assert call.results == ("error", "error", "error")


def test_page_timeout_has_no_attempts():
    # 関数のタイムアウトでは、errorMessage は JSON にならない。
    call = make({"errorType": "Sandbox.Timedout", "errorMessage": "Task timed out after 10.00 seconds"}, error="Unhandled")
    assert not call.ok and call.results == ()


def test_throttled_attempt_is_visible():
    call = make({"recommendationsShown": False, "attempts": [{"result": "throttled", "ms": 5}]})
    assert call.throttled


def test_round_trip_through_json():
    call = make({"recommendationsShown": True, "attempts": [{"result": "ok", "ms": 110}]})
    assert Call.from_dict(json.loads(json.dumps(call.to_dict()))) == call


def test_unexpected_failure_is_not_counted_as_a_page_error():
    # 権限の不足などの設定の誤りを、障害による失敗に混ぜない。呼ぶ側は、この例外で測定をやめる。
    with pytest.raises(RuntimeError, match="AccessDenied"):
        make({"errorType": "ClientError", "errorMessage": "AccessDenied: not authorized"}, error="Unhandled")
