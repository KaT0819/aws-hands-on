# Lambda の同時実行を、決めた数までに抑えるための枠。
import threading

# 備えごとに、1 回の表示で、おすすめの関数の実行が最大でいくつ重なるか。
# 時間切れのあとに再試行する備えでは、試す回数だけ重なる。再試行しないか、エラーのときだけなら、重ならない。
MAX_OVERLAP = {"none": 1, "timeout": 1, "retry": 3, "fallback": 3, "fallback-no-retry": 1, "fallback-retry-errors": 1}

# 待つのをやめた実行が終わるまでの余裕（おすすめの関数の本来の処理と、起動にかかる時間）。
MARGIN_SECONDS = 0.5


def concurrency_cost(strategy):
    """1 回の表示で、同時に動く可能性がある関数の数。"""
    # 呼び出し元が待つのをやめても、おすすめの関数は動き続ける。再試行すると、前の実行に次の実行が重なる。
    return 1 + MAX_OVERLAP[strategy]


def linger_seconds(timed_out, delay_seconds):
    """ページの応答のあと、枠を返すまでに待つ秒数。"""
    # 待つのをやめた実行がなければ、すぐに返してよい。
    return delay_seconds + MARGIN_SECONDS if timed_out else 0


class WeightedSlots:
    """まとめて複数の枠を取れるセマフォ。threading.Semaphore は、枠を 1 つずつしか取れない。"""

    def __init__(self, capacity):
        self.capacity = capacity
        self.free = capacity
        self.changed = threading.Condition()

    def acquire(self, count):
        if count > self.capacity:
            raise ValueError(f"枠は {self.capacity} までです: {count}")
        with self.changed:
            # 必要な数の枠が空くまで待つ。
            self.changed.wait_for(lambda: self.free >= count)
            self.free -= count

    def release(self, count):
        with self.changed:
            self.free += count
            self.changed.notify_all()
