"""注文を、決めた間隔で同時に 4 件ずつ送り、結果を記録する。呼び出しの中身は引数で受け取る。"""

import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from rollout import orders

# 同時に送る注文の数。Lambda の同時実行も、この数を超えない。
MAX_CONCURRENCY = 4
# 並べ替えの種。同じ条件の回で、送る順番をそろえる。
SEED = 8


@dataclass(frozen=True)
class Reply:
    """関数の応答から読み取った内容。"""

    status: str
    calculation: str | None = None
    version: str | None = None
    environment_id: str | None = None
    discount: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class Record:
    """注文 1 件の記録。at は、送った時刻（エポック秒）。"""

    at: float
    user_id: str
    rank: str
    status: str
    calculation: str | None
    version: str | None
    environment_id: str | None
    discount: int | None
    error: str | None


def parse_reply(function_error, body):
    # FunctionError がなければ、関数は正常に終わっている。
    if not function_error:
        return Reply("ok", body["calculation"], body["configVersion"], body["environmentId"], body["discount"])
    # 例外で終わった場合は、例外の種類とメッセージを残す。
    error = f"{body.get('errorType')}: {body.get('errorMessage')}"
    # 割引率の属性がないエラーは、新しい計算でだけ起きる。ほかのエラーは、どちらの計算かを決めつけない。
    from_new = body.get("errorType") == "KeyError" and "_percent" in body.get("errorMessage", "")
    return Reply("error", "new" if from_new else None, error=error)


def send_rounds(users, invoke, rounds=None, interval=0.4, should_stop=lambda: False, clock=time):
    """全員が 1 回ずつ注文する周を、rounds 回、または should_stop が真になるまでくり返す。"""
    rng = random.Random(SEED)
    records = []
    done = 0
    # 次に送る時刻。処理にかかった時間に関係なく、一定の間隔で送るために使う。
    next_at = clock.time()

    def send(user):
        # 送った時刻と応答を、1 件の記録にまとめる。
        at = clock.time()
        reply = invoke(user)
        return Record(at, user.user_id, user.rank, reply.status, reply.calculation, reply.version,
                      reply.environment_id, reply.discount, reply.error)

    with ThreadPoolExecutor(MAX_CONCURRENCY) as pool:
        while rounds is None or done < rounds:
            for batch in orders.shuffled_batches(users, MAX_CONCURRENCY, rng):
                if should_stop():
                    return records
                # 4 件を同時に送り、4 件とも返ってから次へ進む。
                records.extend(pool.map(send, batch))
                # 次の時刻まで待つ。遅れた場合は、たまった分をまとめて送らず、今の時刻から数え直す。
                next_at = max(next_at + interval, clock.time())
                # 時計を読む間にも時刻は進むため、待つ秒数が負にならないようにする。
                clock.sleep(max(next_at - clock.time(), 0))
            done += 1
    return records
