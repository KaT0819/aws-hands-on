# 注文を計算する Lambda の関数のテスト。AppConfig Agent への HTTP の要求は、偽物に置き換える。
import io
import json

import handler
import pytest

# 不具合のある設定。ゲストの割引率が入っていない。
BUGGY_FLAG = {"enabled": True, "gold_percent": 15, "silver_percent": 10}
# 不具合を直した設定。
FIXED_FLAG = {**BUGGY_FLAG, "guest_percent": 5}


class FakeAgent:
    """AppConfig Agent の代わり。受け取った要求を記録し、決めたフラグを返す。"""

    def __init__(self, flag, version="1"):
        self.flag = flag
        self.version = version
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        response = io.BytesIO(json.dumps(self.flag).encode())
        response.headers = {"Configuration-Version": self.version}
        return response


@pytest.fixture
def agent(monkeypatch):
    # 処理時間の模擬（sleep）を 0 秒にする。
    monkeypatch.setattr(handler, "PROCESSING_SECONDS", 0)

    def install(flag, version="1"):
        fake = FakeAgent(flag, version)
        monkeypatch.setattr(handler, "urlopen", fake)
        return fake

    return install


def order(rank="gold", use_entity_id=True):
    return {"userId": "user-001", "rank": rank, "amount": 10000, "useEntityId": use_entity_id}


def test_flag_off_uses_old_calculation(agent):
    # フラグがオフなら、ランクに関係なく、これまでの一律の割引率を使う。
    agent({"enabled": False})
    for rank in ("gold", "silver", "guest"):
        result = handler.lambda_handler(order(rank), None)
        assert (result["calculation"], result["discount"]) == ("old", 300)


@pytest.mark.parametrize(("rank", "discount"), [("gold", 1500), ("silver", 1000), ("guest", 500)])
def test_fixed_flag_uses_new_calculation(agent, rank, discount):
    agent(FIXED_FLAG, version="3")
    result = handler.lambda_handler(order(rank), None)
    assert (result["calculation"], result["discount"], result["configVersion"]) == ("new", discount, "3")


def test_buggy_flag_fails_only_for_guest(agent):
    # ゲストの割引率がない設定では、ゲストの注文だけがエラーになる。
    agent(BUGGY_FLAG)
    assert handler.lambda_handler(order("silver"), None)["calculation"] == "new"
    with pytest.raises(KeyError, match="guest_percent"):
        handler.lambda_handler(order("guest"), None)


def test_entity_id_header_is_sent_only_when_requested(agent):
    fake = agent({"enabled": False})
    handler.lambda_handler(order(use_entity_id=True), None)
    handler.lambda_handler(order(use_entity_id=False), None)
    # urllib は、ヘッダー名の 2 文字目以降を小文字にして持つ。
    assert fake.requests[0].get_header("Entity-id") == "user-001"
    assert fake.requests[1].get_header("Entity-id") is None


def test_rollout_name_is_prefixed_to_entity_id(agent):
    # 公開の名前を足すと、公開ごとに違う Entity-Id になり、先に新しい設定が届く人が変わる。
    fake = agent({"enabled": False})
    result = handler.lambda_handler({**order(), "rolloutName": "discount-2"}, None)
    assert fake.requests[0].get_header("Entity-id") == "discount-2:user-001"
    # 応答の人の ID は、元のまま返す。
    assert result["userId"] == "user-001"


def test_flag_url_points_to_local_agent(agent):
    fake = agent({"enabled": False})
    handler.lambda_handler(order(), None)
    assert fake.requests[0].full_url == (
        "http://localhost:2772/applications/hands-on-008-shop/environments/prod"
        "/configurations/order-flags?flag=new_discount"
    )


def test_same_process_reports_same_environment_id(agent):
    # 実行環境の ID は、プロセスごとに 1 つ。どの実行環境が答えたかを、応答から見分けるために使う。
    agent({"enabled": False})
    first = handler.lambda_handler(order(), None)["environmentId"]
    second = handler.lambda_handler(order(), None)["environmentId"]
    assert first and first == second
