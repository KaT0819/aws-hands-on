"""100 人分の注文を定義し、送る順番を決める。AWS は呼ばない。"""

from dataclasses import dataclass

# 注文する人の数。割合がそのまま % になるように、100 人にする。
USER_COUNT = 100
# 1 件の注文の金額（円）。全員同じにして、割引額の違いが計算の違いだけで決まるようにする。
ORDER_AMOUNT = 10000


@dataclass(frozen=True)
class User:
    """注文する人。"""

    user_id: str
    rank: str


def _rank(number):
    # 番号の下 1 桁で決める。1〜3 はゲスト、4〜8 はシルバー、9 と 0 はゴールド。
    digit = number % 10
    if digit in (1, 2, 3):
        return "guest"
    return "silver" if 4 <= digit <= 8 else "gold"


def build_users():
    # user-001 から user-100 まで。ゲスト 30 人、シルバー 50 人、ゴールド 20 人になる。
    return [User(f"user-{number:03d}", _rank(number)) for number in range(1, USER_COUNT + 1)]


def shuffled_batches(users, size, rng):
    # 順番を並べ替えてから、同時に送る数ずつに分ける。
    shuffled = rng.sample(users, len(users))
    return [shuffled[start:start + size] for start in range(0, len(shuffled), size)]


def payload(user, use_entity_id, rollout_name=None):
    # 関数に渡す注文の内容。公開の名前は、指定したときだけ入れる。
    order = {"userId": user.user_id, "rank": user.rank, "amount": ORDER_AMOUNT, "useEntityId": use_entity_id}
    return {**order, "rolloutName": rollout_name} if rollout_name else order
