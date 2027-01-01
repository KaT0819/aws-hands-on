# 注文を流す処理のテスト。時計と呼び出しは偽物に置き換える。
import threading
import time

from rollout import orders, sender


class FakeClock:
    """進み具合を、試験から決められる時計。"""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        # 本物の time.sleep と同じように、負の秒数を受け付けない。
        assert seconds >= 0
        self.now += seconds


def test_never_more_than_four_in_flight():
    # アカウントの同時実行の上限をほかの作業と共有しているため、同時に送る数を 4 に抑える。
    lock = threading.Lock()
    state = {"now": 0, "max": 0}

    def invoke(user):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.002)
        with lock:
            state["now"] -= 1
        return sender.Reply(status="ok", calculation="old")

    records = sender.send_rounds(orders.build_users(), invoke, rounds=2, interval=0)
    assert len(records) == 200
    assert state["max"] <= sender.MAX_CONCURRENCY == 4


def test_stops_when_should_stop_returns_true():
    clock = FakeClock()
    records = sender.send_rounds(
        orders.build_users(), lambda user: sender.Reply(status="ok", calculation="old"),
        interval=0.5, should_stop=lambda: clock.now >= 1002, clock=clock,
    )
    # 0.5 秒ごとに 4 件。2 秒で 4 回送って止まる。
    assert len(records) == 16


def test_record_keeps_user_and_reply():
    clock = FakeClock()
    reply = sender.Reply(status="ok", calculation="new", version="2", environment_id="abc", discount=1500)
    record = sender.send_rounds(orders.build_users(), lambda user: reply, rounds=1, interval=0.4, clock=clock)[0]
    assert (record.at, record.calculation, record.version, record.environment_id) == (1000.0, "new", "2", "abc")
    assert record.user_id.startswith("user-")


def test_parse_reply_ok():
    body = {"calculation": "old", "configVersion": "1", "environmentId": "e1", "discount": 300}
    assert sender.parse_reply(None, body) == sender.Reply("ok", "old", "1", "e1", 300, None)


def test_parse_reply_function_error_from_new_calculation():
    # ゲストの割引率がないエラーは、新しい計算でだけ起きる。
    reply = sender.parse_reply("Unhandled", {"errorType": "KeyError", "errorMessage": "'guest_percent'"})
    assert (reply.status, reply.calculation, reply.error) == ("error", "new", "KeyError: 'guest_percent'")


def test_parse_reply_other_function_error():
    # 設定を取得できないなど、ほかのエラーは、どちらの計算かを決めつけない。
    reply = sender.parse_reply("Unhandled", {"errorType": "HTTPError", "errorMessage": "HTTP Error 404: Not Found"})
    assert (reply.status, reply.calculation) == ("error", None)
