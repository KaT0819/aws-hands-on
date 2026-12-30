# CloudFront を呼び、最初の 1 バイトまでの時間を測る。
import http.client
import time
from dataclasses import dataclass

COOKIE_NAME = "__Host-viewer"


@dataclass
class Response:
    status: int
    headers: dict
    body: bytes
    ms: float  # リクエストを送り始めてから、応答の先頭を受け取るまでのミリ秒
    new_connection: bool  # この回に接続を作り直したか

    @property
    def cached(self):
        return self.headers.get("x-cache", "").startswith(("Hit", "RefreshHit"))

    @property
    def pop(self):
        return self.headers.get("x-amz-cf-pop", "-")


def classify(response):
    # 応答を、閲覧者から見た結果に分ける。
    text = response.body.decode("utf-8", "replace")
    if response.status == 200:
        return "表示（キャッシュ）" if response.cached else "表示（オリジン）"
    if "ご契約を確認できませんでした" in text:
        return "契約切れの案内"
    if "ただいま契約を確認できません" in text:
        return "確認できない案内"
    if response.status == 503:
        return "CloudFront のエラー画面"
    return f"拒否（{response.status}）"


class Session:
    # 1 本の接続を使い回す。接続の準備にかかる時間を、測定に混ぜないため。
    def __init__(self, host, connect=None):
        self.host = host
        self._connect = connect or (lambda h: http.client.HTTPSConnection(h, timeout=10))
        self.connection = None

    def get(self, path, token=None):
        headers = {"Cookie": f"{COOKIE_NAME}={token}"} if token else {}
        if self.connection is None:
            self.connection = self._connect(self.host)
        # 接続がなければ、時間を測り始める前に作る。
        new = self.connection.sock is None
        if new:
            self.connection.connect()
        started = time.perf_counter()
        self.connection.request("GET", path, headers=headers)
        raw = self.connection.getresponse()
        ms = (time.perf_counter() - started) * 1000
        # 本文を最後まで読み、次のリクエストで同じ接続を使えるようにする。
        body = raw.read()
        names = {name.lower(): value for name, value in raw.getheaders()}
        return Response(raw.status, names, body, ms, new)
