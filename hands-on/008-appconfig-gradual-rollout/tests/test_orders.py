# 100 人分の注文の定義と、送る順番のテスト。
import random
from collections import Counter

from rollout import orders


def test_one_hundred_unique_users():
    users = orders.build_users()
    assert len({user.user_id for user in users}) == 100


def test_rank_distribution():
    # ゲスト 30 人が、不具合の影響を受け得る人になる。
    assert Counter(user.rank for user in orders.build_users()) == {"gold": 20, "silver": 50, "guest": 30}


def test_round_contains_every_user_once_in_batches_of_four():
    batches = orders.shuffled_batches(orders.build_users(), 4, random.Random(1))
    assert [len(batch) for batch in batches] == [4] * 25
    assert len({user.user_id for batch in batches for user in batch}) == 100


def test_rounds_use_different_order():
    # 毎回同じ順番にすると、同じ人が同じ実行環境に当たりやすくなるため、並べ替える。
    rng = random.Random(1)
    users = orders.build_users()
    assert orders.shuffled_batches(users, 4, rng) != orders.shuffled_batches(users, 4, rng)


def test_payload():
    user = orders.build_users()[0]
    assert orders.payload(user, use_entity_id=False) == {
        "userId": "user-001", "rank": user.rank, "amount": 10000, "useEntityId": False,
    }


def test_payload_with_rollout_name():
    # 公開の名前は、指定したときだけ入れる。
    user = orders.build_users()[0]
    assert orders.payload(user, True, "discount-2")["rolloutName"] == "discount-2"
