# 契約の状態を、DynamoDB と KeyValueStore に書く。
from pathlib import Path

# KeyValueStore の API を呼んだ回数を残すファイル。1,000 回で 1 USD かかるため、数えて上限で止める。
COUNTER_PATH = Path(__file__).resolve().parents[1] / ".kvs-api-calls"
MAX_KVS_CALLS = 100


class Dynamo:
    def __init__(self, client, table):
        self.client = client
        self.table = table

    def set(self, key, status):
        # 契約の状態だけを書き換え、ほかの属性は残す。status は予約語のため、別名で指定する。
        self.client.update_item(
            TableName=self.table,
            Key={"viewer": {"S": key}},
            UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": {"S": status}},
        )

    def put(self, key, attributes):
        # 投入用。閲覧者 1 人分の項目を作る。
        item = {"viewer": {"S": key}, **{name: {"S": value} for name, value in attributes.items()}}
        self.client.put_item(TableName=self.table, Item=item)


class KeyValueStore:
    def __init__(self, client, arn, counter_path=COUNTER_PATH):
        self.client = client
        self.arn = arn
        self.counter_path = Path(counter_path)
        self.etag = None

    def _call(self, name, **kwargs):
        # 呼ぶ前に回数を数え、上限に達していれば呼ばない。
        count = int(self.counter_path.read_text()) if self.counter_path.exists() else 0
        if count >= MAX_KVS_CALLS:
            raise SystemExit(f"KeyValueStore の API の呼び出しが {MAX_KVS_CALLS} 回に達したため、止めました。")
        self.counter_path.write_text(str(count + 1))
        response = getattr(self.client, name)(KvsARN=self.arn, **kwargs)
        # 書き込みには最新の ETag が要る。応答の値を次に使い、取り直しの呼び出しを減らす。
        self.etag = response["ETag"]
        return response

    def _write(self, name, **kwargs):
        if self.etag is None:
            self._call("describe_key_value_store")
        self._call(name, IfMatch=self.etag, **kwargs)

    def set(self, key, status):
        self._write("put_key", Key=key, Value=status)

    def set_many(self, statuses):
        # 最大 50 件までを、1 回の呼び出しでまとめて書く。
        self._write("update_keys", Puts=[{"Key": k, "Value": v} for k, v in statuses.items()])
