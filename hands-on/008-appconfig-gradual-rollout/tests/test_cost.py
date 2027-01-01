# 費用の計算のテスト。
import pytest

from rollout import cost


def test_estimate():
    result = cost.estimate(invocations=1_000_000, average_seconds=0.3, memory_mb=128,
                           config_requests=1_000_000, configs_received=100)
    assert result["lambda_usd"] == pytest.approx(0.2 + 1_000_000 * 0.3 * 0.125 * 0.0000133334)
    assert result["appconfig_usd"] == pytest.approx(0.2 + 0.08)
    assert result["total_usd"] == pytest.approx(result["lambda_usd"] + result["appconfig_usd"])


def test_negative_count_is_rejected():
    with pytest.raises(ValueError):
        cost.estimate(-1, 0.3, 128, 0, 0)
