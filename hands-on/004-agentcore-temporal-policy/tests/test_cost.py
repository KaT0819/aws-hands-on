# 費用の計算のテスト。単価は料金のページの値を使う。
import pytest

from temporal_check import cost


def test_estimate_for_small_run():
    # 100 回の呼び出しと 100 回の認可の判定で、合計は 0.003 USD になる。
    result = cost.estimate(gateway_invocations=100, authorization_requests=100)
    assert result["gateway_usd"] == pytest.approx(0.0005)
    assert result["policy_usd"] == pytest.approx(0.0025)
    assert result["total_usd"] == pytest.approx(0.003)


def test_estimate_zero():
    result = cost.estimate(gateway_invocations=0, authorization_requests=0)
    assert result["total_usd"] == 0


def test_estimate_rejects_negative():
    # 負の回数は、入力の誤りとして扱う。
    with pytest.raises(ValueError):
        cost.estimate(gateway_invocations=-1, authorization_requests=0)
