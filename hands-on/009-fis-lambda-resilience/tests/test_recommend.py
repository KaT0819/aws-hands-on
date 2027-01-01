# おすすめの関数のテスト。
import recommend


def test_returns_items_for_the_product(monkeypatch):
    waits = []
    monkeypatch.setattr(recommend.time, "sleep", waits.append)
    assert recommend.lambda_handler({"productId": "P-100"}, None) == {"items": ["P-201", "P-202", "P-203"]}
    # 検索にかかる時間の代わりに、0.1 秒待つ。
    assert waits == [0.1]
