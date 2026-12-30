# 契約の状態を DynamoDB と KeyValueStore に書く処理のテスト。クライアントは差し替える。
from report_gate.contracts import Dynamo, KeyValueStore


class FakeKvs:
    def __init__(self):
        self.calls = []

    def describe_key_value_store(self, **kw):
        self.calls.append(("describe", kw))
        return {"ETag": "E0"}

    def put_key(self, **kw):
        self.calls.append(("put", kw))
        return {"ETag": f"E{len(self.calls)}"}

    def update_keys(self, **kw):
        self.calls.append(("update", kw))
        return {"ETag": f"E{len(self.calls)}"}


def test_kvs_reuses_etag_and_counts_calls(tmp_path):
    counter = tmp_path / "calls"
    fake = FakeKvs()
    store = KeyValueStore(fake, "arn", counter)
    store.set("h1", "active")
    store.set("h2", "expired")
    # ETag は最初の 1 回だけ取りに行き、そのあとは前の応答の値を使う。
    assert [name for name, _ in fake.calls] == ["describe", "put", "put"]
    assert fake.calls[1][1]["IfMatch"] == "E0"
    assert fake.calls[2][1]["IfMatch"] == "E2"
    assert counter.read_text() == "3"


def test_kvs_counter_continues_from_file(tmp_path):
    counter = tmp_path / "calls"
    counter.write_text("7")
    KeyValueStore(FakeKvs(), "arn", counter).set("h", "active")
    assert counter.read_text() == "9"


def test_kvs_writes_many_keys_in_one_call(tmp_path):
    fake = FakeKvs()
    KeyValueStore(fake, "arn", tmp_path / "calls").set_many({"h1": "active", "h2": "expired"})
    assert [name for name, _ in fake.calls] == ["describe", "update"]
    assert fake.calls[1][1]["Puts"] == [{"Key": "h1", "Value": "active"}, {"Key": "h2", "Value": "expired"}]


def test_kvs_stops_before_the_call_limit(tmp_path):
    import pytest

    counter = tmp_path / "calls"
    counter.write_text("100")
    fake = FakeKvs()
    with pytest.raises(SystemExit, match="100"):
        KeyValueStore(fake, "arn", counter).set("h", "active")
    assert fake.calls == []


def test_dynamo_updates_only_status():
    calls = []

    class Fake:
        def update_item(self, **kw):
            calls.append(kw)

    Dynamo(Fake(), "table").set("h1", "expired")
    assert calls[0]["TableName"] == "table"
    assert calls[0]["Key"] == {"viewer": {"S": "h1"}}
    assert calls[0]["ExpressionAttributeValues"] == {":s": {"S": "expired"}}
