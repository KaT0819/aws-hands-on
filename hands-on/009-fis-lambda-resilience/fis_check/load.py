# 商品ページを、決めた同時実行の範囲で呼び続ける。
import itertools
import threading
import time

from fis_check.slots import WeightedSlots, concurrency_cost, linger_seconds


class Load:
    def __init__(self, invoke, strategies, capacity=4, interval=0.25, delay_seconds=0.0, sleep=time.sleep):
        # 備えの名前を渡すと、商品ページを 1 回呼んで Call を返す関数。
        self.invoke = invoke
        # 比べる備え。同じ障害の中で比べるため、順番に 1 回ずつ呼ぶ。
        self.strategies = strategies
        self.slots = WeightedSlots(capacity)
        # 呼び出しを始める間隔の下限（秒）。呼び出しが速く終わるときに、回数が増えすぎるのを防ぐ。
        self.interval = interval
        # この実験で、おすすめの関数を遅くする秒数。
        self.delay_seconds = delay_seconds
        self.sleep = sleep
        self.calls = []
        # 途中で呼び出しをやめた理由。
        self.aborted = None
        self._stopping = threading.Event()
        self._workers = []
        self._dispatcher = threading.Thread(target=self._dispatch, daemon=True)

    def start(self):
        self._dispatcher.start()

    def stop(self):
        """新しい呼び出しを始めるのをやめ、動いている呼び出しが終わるのを待って、記録を返す。"""
        self._stopping.set()
        self._dispatcher.join()
        for worker in self._workers:
            worker.join()
        return sorted(self.calls, key=lambda call: call.started_at)

    def _dispatch(self):
        for strategy in itertools.cycle(self.strategies):
            cost = concurrency_cost(strategy)
            # 必要な枠が空くまで待つ。ここで待つので、同時実行は枠の数を超えない。
            self.slots.acquire(cost)
            if self._stopping.is_set():
                self.slots.release(cost)
                return
            worker = threading.Thread(target=self._run, args=(strategy, cost), daemon=True)
            self._workers.append(worker)
            worker.start()
            self._stopping.wait(self.interval)

    def _run(self, strategy, cost):
        try:
            call = self.invoke(strategy)
            self.calls.append(call)
            if call.throttled:
                self._abort("スロットリングが起きました")
            # 待つのをやめた実行が終わるまで、枠を返さない。
            linger = linger_seconds(call.timed_out, self.delay_seconds)
            if linger:
                self.sleep(linger)
        except Exception as error:
            # 通信の失敗などは結果に混ぜず、理由を残して終わる。
            self._abort(f"{type(error).__name__}: {error}")
        finally:
            self.slots.release(cost)

    def _abort(self, reason):
        # 最初の理由だけを残す。
        self.aborted = self.aborted or reason
        self._stopping.set()
