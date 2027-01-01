# 商品ページの呼び出し 1 回の結果を表すデータと、Lambda の応答からの読み取り。
import base64
import json
import re
from dataclasses import asdict, dataclass

# 関数の実行時間が書かれている行。Billed Duration と Init Duration を拾わないように、行の先頭から合わせる。
REPORT_LINE = re.compile(r"^REPORT RequestId: \S+\s+Duration: ([\d.]+) ms", re.MULTILINE)


@dataclass(frozen=True)
class Call:
    # どの備えで呼んだか。
    strategy: str
    # 呼び始めた時刻（UNIX 時間の秒）。
    started_at: float
    # 商品ページを表示できたか。
    ok: bool
    # おすすめも表示できたか。
    recommendations_shown: bool
    # 商品ページの関数の実行時間。PC とリージョンの間の通信と、コールドスタートの初期化を含まない。
    duration_ms: float
    # PC から見た応答の時間。
    client_ms: float
    # おすすめの関数を呼んだ結果（ok、error、timeout、throttled）を、試した順に並べたもの。
    results: tuple

    @property
    def timed_out(self):
        return "timeout" in self.results

    @property
    def throttled(self):
        return "throttled" in self.results

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{**data, "results": tuple(data["results"])})


def log_duration_ms(log_result):
    """Invoke の応答に付くログの末尾（base64）から、関数の実行時間を読む。"""
    match = REPORT_LINE.search(base64.b64decode(log_result).decode("utf-8", "replace"))
    if match is None:
        raise ValueError("ログに REPORT の行がありません")
    return float(match.group(1))


def call_from_response(strategy, started_at, client_ms, log_result, function_error, payload):
    """商品ページの関数の応答を、Call に直す。"""
    body = json.loads(payload)
    # 障害で起きる失敗は、おすすめが取れないこと（PageError）と、関数のタイムアウトの 2 つ。
    # それ以外は設定の誤りなので、結果に混ぜずに、測定をやめる。
    if function_error and body.get("errorType") not in ("PageError", "Sandbox.Timedout"):
        raise RuntimeError(f"商品ページの関数の、見込みにない失敗です: {body.get('errorType')}: {body.get('errorMessage')}")
    if function_error:
        # ページが失敗したときは、errorMessage の中の JSON から、試した結果を読む。
        try:
            attempts = json.loads(body.get("errorMessage", ""))["attempts"]
        except (ValueError, KeyError, TypeError):
            # 関数のタイムアウトでは、試した結果がない。
            attempts = []
    else:
        attempts = body["attempts"]
    return Call(
        strategy=strategy,
        started_at=started_at,
        ok=not function_error,
        recommendations_shown=not function_error and body["recommendationsShown"],
        duration_ms=log_duration_ms(log_result),
        client_ms=client_ms,
        results=tuple(attempt["result"] for attempt in attempts),
    )
