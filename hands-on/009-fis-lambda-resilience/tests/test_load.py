# 商品ページを呼び続ける処理のテスト。AWS の代わりに、同時に動いている数を数える偽物を使う。
import threading
import time

from fis_check.calls import Call
from fis_check.load import Load
from fis_check.slots import concurrency_cost


class FakePage:
    """呼ばれているあいだの、関数の同時実行の数（最悪の場合）を記録する。"""

    def __init__(self, results=("ok",), seconds=0.005):
        self.results, self.seconds = results, seconds
        self.lock = threading.Lock()
        self.running = self.peak = 0
        self.order = []

    def __call__(self, strategy):
        cost = concurrency_cost(strategy)
        with self.lock:
            self.order.append(strategy)
            self.running += cost
            self.peak = max(self.peak, self.running)
        time.sleep(self.seconds)
        with self.lock:
            self.running -= cost
        return Call(strategy, time.time(), True, True, 100.0, 200.0, self.results)


def run(page, strategies, seconds=0.15, **options):
    load = Load(page, strategies, capacity=4, interval=0, **options)
    load.start()
    time.sleep(seconds)
    return load, load.stop()


def test_strategies_take_turns():
    page = FakePage()
    _, calls = run(page, ["none", "retry", "fallback"])
    assert page.order[:6] == ["none", "retry", "fallback"] * 2
    # 呼び出した数と、記録の数が一致する。
    assert len(calls) == len(page.order)


def test_concurrency_never_exceeds_the_capacity():
    page = FakePage()
    run(page, ["none", "timeout", "retry", "fallback", "fallback-no-retry"])
    assert page.peak == 4


def test_slots_are_kept_while_abandoned_runs_remain():
    # 待つのをやめた実行が残るあいだは、次の呼び出しを始めない。
    waits = []
    page = FakePage(results=("timeout", "timeout", "timeout"))
    run(page, ["retry"], delay_seconds=2.0, sleep=waits.append)
    assert waits and set(waits) == {2.5}


def test_load_stops_by_itself_when_throttled():
    # 同時実行の上限は、同じアカウントのほかの関数と共有する。スロットリングが起きたら、すぐに呼び出しをやめる。
    page = FakePage(results=("throttled",))
    load, calls = run(page, ["none"])
    assert load.aborted
    assert len(calls) <= 2


def test_load_stops_by_itself_on_an_unexpected_error():
    def broken(strategy):
        raise RuntimeError("network")

    load, calls = run(broken, ["none"])
    assert load.aborted and "network" in load.aborted
    assert calls == []
