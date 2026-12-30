# 応答の分類と、連続した接続での測定のテスト。通信は差し替える。
from report_gate.web import Response, Session, classify


def test_classify():
    ok = Response(200, {"x-cache": "Hit from cloudfront"}, b"", 1.0, False)
    miss = Response(200, {"x-cache": "Miss from cloudfront"}, b"", 1.0, False)
    ended = Response(403, {}, "ご契約を確認できませんでした".encode(), 1.0, False)
    unknown = Response(503, {}, "ただいま契約を確認できません".encode(), 1.0, False)
    raw = Response(503, {}, b"<H1>503 ERROR</H1>", 1.0, False)
    raw403 = Response(403, {}, b"<Code>AccessDenied</Code>", 1.0, False)
    assert classify(ok) == "表示（キャッシュ）"
    assert classify(miss) == "表示（オリジン）"
    assert classify(ended) == "契約切れの案内"
    assert classify(unknown) == "確認できない案内"
    assert classify(raw) == "CloudFront のエラー画面"
    assert classify(raw403) == "拒否（403）"


class FakeRaw:
    status = 200

    def __init__(self, will_close=False):
        self.will_close = will_close

    def getheaders(self):
        return [("X-Cache", "Hit from cloudfront")]

    def read(self):
        return b"body"


class FakeConnection:
    made = 0

    def __init__(self, fail_first=False):
        type(self).made += 1
        self.sock = None
        self.requests = []

    def connect(self):
        self.sock = object()

    def request(self, method, path, headers):
        self.requests.append((method, path, headers))

    def getresponse(self):
        return FakeRaw()

    def close(self):
        self.sock = None


def test_session_reuses_connection_and_sends_cookie():
    FakeConnection.made = 0
    session = Session("example.test", connect=lambda _host: FakeConnection())
    first = session.get("/open/report.html")
    second = session.get("/fetch/report.html", token="t")
    assert FakeConnection.made == 1
    # 最初の 1 回だけが新しい接続になる。
    assert (first.new_connection, second.new_connection) == (True, False)
    assert session.connection.requests[0][2] == {}
    assert session.connection.requests[1][2] == {"Cookie": "__Host-viewer=t"}
    assert second.headers["x-cache"] == "Hit from cloudfront"
