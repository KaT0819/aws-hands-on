"""設定が反映されるまでの 403 を、待って再試行する処理のテスト。"""

import pytest
from botocore.exceptions import ClientError

from agent_identity import retry


def _error(code, status):
    return ClientError({"Error": {"Code": code, "Message": "m"}, "ResponseMetadata": {"HTTPStatusCode": status}}, "InvokeAgentRuntime")


def test_access_denied_403_is_treated_as_propagation_delay():
    assert retry.is_access_denied(_error("AccessDeniedException", 403)) is True


def test_other_errors_are_not_retried():
    assert retry.is_access_denied(_error("ValidationException", 400)) is False
    assert retry.is_access_denied(RuntimeError("x")) is False


def test_returns_result_after_retrying_and_records_waits():
    calls, sleeps = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise _error("AccessDeniedException", 403)
        return "ok"

    outcome = retry.call_with_retry(flaky, retry.is_access_denied, attempts=5, wait_seconds=30, sleep=sleeps.append)
    assert outcome.value == "ok"
    assert outcome.attempts == 3
    assert sleeps == [30, 30]


def test_raises_last_error_when_attempts_run_out():
    sleeps = []

    def always():
        raise _error("AccessDeniedException", 403)

    with pytest.raises(ClientError):
        retry.call_with_retry(always, retry.is_access_denied, attempts=3, wait_seconds=1, sleep=sleeps.append)
    assert sleeps == [1, 1]


def test_non_retryable_error_is_raised_at_once():
    sleeps = []

    def bad():
        raise _error("ValidationException", 400)

    with pytest.raises(ClientError):
        retry.call_with_retry(bad, retry.is_access_denied, attempts=3, wait_seconds=1, sleep=sleeps.append)
    assert sleeps == []


def test_on_retry_is_called_with_attempt_number_and_error():
    seen = []

    def flaky():
        if not seen:
            raise _error("AccessDeniedException", 403)
        return 1

    retry.call_with_retry(flaky, retry.is_access_denied, attempts=2, wait_seconds=0, sleep=lambda s: None, on_retry=lambda n, e: seen.append(n))
    assert seen == [1]
