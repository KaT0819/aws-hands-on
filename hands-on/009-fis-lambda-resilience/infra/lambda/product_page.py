# 商品ページを返す関数。おすすめの関数を呼び、失敗したときの備えを、要求ごとに切り替えられるようにする。
import json
import os
import time
from dataclasses import dataclass

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError

# おすすめの関数の名前と、待つ時間の上限（秒）は、Terraform が環境変数で渡す。
RECOMMEND_FUNCTION_NAME = os.environ["RECOMMEND_FUNCTION_NAME"]
RECOMMEND_TIMEOUT_SECONDS = float(os.environ["RECOMMEND_TIMEOUT_SECONDS"])
# 10 秒単位で集計できるエラーのメトリクスを出すときだけ、名前空間が入る。空なら出さない。
ERROR_METRIC_NAMESPACE = os.environ.get("ERROR_METRIC_NAMESPACE", "")

# 商品の情報（実際にはデータベースから取る）。
PRODUCTS = {"P-100": {"id": "P-100", "name": "コーヒーミル", "price": 4980}}


@dataclass(frozen=True)
class Strategy:
    # 待つ時間に上限を付けるか。
    bounded: bool
    # おすすめの関数を呼ぶ回数の上限（1 回目を含む）。
    max_attempts: int
    # 失敗したときに、おすすめなしでページを表示するか。
    fallback: bool
    # 時間切れのあとにも再試行するか。False なら、すぐに返ったエラーのときだけ再試行する。
    retry_after_timeout: bool = True


# 比べる備え。同じ障害の中で比べるため、関数を分けずに、要求の strategy で選ぶ。
STRATEGIES = {
    # 対策なし: SDK の既定の設定で呼び、失敗したらページも失敗する。
    "none": Strategy(bounded=False, max_attempts=1, fallback=False),
    # (a) 待つ時間の上限だけを付ける。
    "timeout": Strategy(bounded=True, max_attempts=1, fallback=False),
    # (b) 再試行を足す。
    "retry": Strategy(bounded=True, max_attempts=3, fallback=False),
    # (c) 再試行しても失敗したら、おすすめなしで表示する。
    "fallback": Strategy(bounded=True, max_attempts=3, fallback=True),
    # (c') 再試行せずに、おすすめなしで表示する。
    "fallback-no-retry": Strategy(bounded=True, max_attempts=1, fallback=True),
    # (d) エラーのときだけ再試行し、時間切れなら、すぐにおすすめなしで表示する。
    "fallback-retry-errors": Strategy(bounded=True, max_attempts=3, fallback=True, retry_after_timeout=False),
}

# Lambda のクライアント。初回の呼び出しが遅くならないように、関数の初期化のときに作る。
CLIENTS = {
    # 上限なし: SDK の既定の設定（応答を最大 60 秒待つ）。
    False: boto3.client("lambda"),
    # 上限あり: 接続と応答の待ち時間を短くする。再試行の回数はこのコードで数えるため、SDK の再試行は止める。
    True: boto3.client(
        "lambda",
        config=Config(
            connect_timeout=RECOMMEND_TIMEOUT_SECONDS,
            read_timeout=RECOMMEND_TIMEOUT_SECONDS,
            retries={"total_max_attempts": 1},
        ),
    ),
}


class RecommendFailed(Exception):
    """おすすめの関数がエラーで終わった。"""

    result = "error"


class RecommendTimedOut(RecommendFailed):
    """待つ時間の上限までに応答がなかった。"""

    result = "timeout"


class RecommendThrottled(RecommendFailed):
    """Lambda の同時実行の上限で、呼び出しが受け付けられなかった。"""

    result = "throttled"


class PageError(Exception):
    """商品ページを表示できなかった。何回試して何が起きたかを、JSON の文字列で持つ。"""

    def __init__(self, attempts):
        self.attempts = attempts
        super().__init__(json.dumps({"message": "recommendations unavailable", "attempts": attempts}))


def invoke_recommend(client, product_id):
    """おすすめの関数を 1 回呼び、商品の一覧を返す。"""
    try:
        response = client.invoke(
            FunctionName=RECOMMEND_FUNCTION_NAME,
            Payload=json.dumps({"productId": product_id}),
        )
    except (ConnectTimeoutError, ReadTimeoutError) as error:
        # ここで待つのをやめても、おすすめの関数の実行は止まらない。
        raise RecommendTimedOut(str(error)) from error
    except ClientError as error:
        if error.response["Error"]["Code"] == "TooManyRequestsException":
            raise RecommendThrottled(str(error)) from error
        # 権限の不足などの設定の誤りは、障害として扱わずにそのまま知らせる。
        raise
    # 関数がエラーで終わっても、HTTP の状態コードは 200 になる。FunctionError の有無で見分ける。
    if "FunctionError" in response:
        raise RecommendFailed(response["FunctionError"])
    return json.loads(response["Payload"].read())["items"]


def fetch_recommendations(recommend, strategy, sleep=time.sleep):
    """備えに従っておすすめを取る。（商品の一覧または None、試した結果の一覧）を返す。"""
    attempts = []
    for number in range(1, strategy.max_attempts + 1):
        started = time.monotonic()
        try:
            items = recommend()
            result = "ok"
        except RecommendFailed as error:
            items = None
            result = error.result
        # 1 回ごとの結果と、かかった時間を残す。
        attempts.append({"result": result, "ms": round((time.monotonic() - started) * 1000)})
        if result == "ok":
            return items, attempts
        # 遅いときは、次も遅い見込みが高い。備えの設定に従って、再試行をやめる。
        if result == "timeout" and not strategy.retry_after_timeout:
            break
        # 次の再試行まで、0.1 秒、0.2 秒と間隔を広げて待つ。最後の失敗のあとは待たない。
        if number < strategy.max_attempts:
            sleep(0.1 * 2 ** (number - 1))
    # すべて失敗した。おすすめなしで表示する備えがあれば None を返し、なければページを失敗させる。
    if strategy.fallback:
        return None, attempts
    raise PageError(attempts)


def write_error_metric(failed):
    """ページが失敗したかどうかを、カスタムメトリクスとして出す。"""
    if not ERROR_METRIC_NAMESPACE:
        return
    # 決まった形の JSON をログに書くと、CloudWatch がメトリクスに変える（埋め込みメトリクス形式）。
    metric = {"Name": "PageErrors", "Unit": "Count", "StorageResolution": 1}
    print(
        json.dumps(
            {
                "_aws": {
                    "Timestamp": int(time.time() * 1000),
                    # ディメンションは付けない。付けると、値の組み合わせごとに別のメトリクスになる。
                    "CloudWatchMetrics": [{"Namespace": ERROR_METRIC_NAMESPACE, "Dimensions": [[]], "Metrics": [metric]}],
                },
                # 成功したときも 0 を出し、アラームが OK に戻れるようにする。
                "PageErrors": int(failed),
            }
        )
    )


def lambda_handler(event, context):
    try:
        page = show_page(event)
    except PageError:
        write_error_metric(failed=True)
        # 例外をそのまま知らせて、関数の失敗（Lambda の Errors のメトリクス）としても数えられるようにする。
        raise
    write_error_metric(failed=False)
    return page


def show_page(event):
    """商品の情報と、おすすめを 1 つのページにまとめる。"""
    name = event.get("strategy", "fallback-retry-errors")
    if name not in STRATEGIES:
        raise ValueError(f"strategy は {', '.join(STRATEGIES)} のどれかにしてください: {name}")
    strategy = STRATEGIES[name]
    # 商品の情報は、おすすめに関係なく取れる。
    product = PRODUCTS[event["productId"]]
    # 備えに合ったクライアントで、おすすめの関数を呼ぶ。
    client = CLIENTS[strategy.bounded]
    items, attempts = fetch_recommendations(lambda: invoke_recommend(client, product["id"]), strategy)
    return {
        "product": product,
        # 取れなかったときは、おすすめの欄を空にして表示する。
        "recommendations": items or [],
        "recommendationsShown": items is not None,
        "attempts": attempts,
    }
