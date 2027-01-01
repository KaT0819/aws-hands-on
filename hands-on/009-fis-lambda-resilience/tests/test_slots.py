# 同時実行の枠のテスト。
import threading

import pytest

from fis_check.slots import WeightedSlots, concurrency_cost, linger_seconds


def test_cost_counts_the_page_and_every_abandoned_run():
    # 対策なしは、商品ページ 1 とおすすめ 1。
    assert concurrency_cost("none") == 2
    assert concurrency_cost("timeout") == 2
    assert concurrency_cost("fallback-no-retry") == 2
    # 再試行は、待つのをやめた実行が残ったまま次を呼ぶ。商品ページ 1 とおすすめ 3。
    assert concurrency_cost("retry") == 4
    assert concurrency_cost("fallback") == 4
    # 時間切れのあとに再試行しなければ、残る実行は 1 つだけ。
    assert concurrency_cost("fallback-retry-errors") == 2


def test_every_strategy_has_a_cost_and_a_label():
    # 関数に備えを足したときに、測る側の表への追加を忘れないようにする。
    import product_page
    from fis_check.report import LABELS
    from fis_check.slots import MAX_OVERLAP

    assert set(MAX_OVERLAP) == set(LABELS) == set(product_page.STRATEGIES)


def test_linger_waits_for_abandoned_runs():
    # 待つのをやめた実行は、遅延と本来の処理が終わるまで残る。
    assert linger_seconds(timed_out=True, delay_seconds=2.0) == 2.5
    assert linger_seconds(timed_out=False, delay_seconds=2.0) == 0
    # 遅延を起こさない実験では待たない。
    assert linger_seconds(timed_out=True, delay_seconds=0) == 0.5


def test_slots_block_until_released():
    slots = WeightedSlots(4)
    slots.acquire(2)
    slots.acquire(2)
    entered = threading.Event()

    def wait_for_all():
        slots.acquire(4)
        entered.set()

    thread = threading.Thread(target=wait_for_all, daemon=True)
    thread.start()
    # 2 つ返しただけでは、4 つの枠は取れない。
    slots.release(2)
    assert not entered.wait(0.05)
    slots.release(2)
    assert entered.wait(1)


def test_more_than_capacity_is_an_error():
    # 待っても取れない数を求められたら、止まらずにエラーにする。
    with pytest.raises(ValueError):
        WeightedSlots(4).acquire(5)
