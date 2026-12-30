# 標準ライブラリだけで、DynamoDB から 1 件を読む。
# boto3 は読み込みに時間がかかり、Lambda の初回の起動が cf.fetch() の 1 秒に間に合わないため、使わない。
import datetime
import hashlib
import hmac
import http.client
import json
import os

HOST = f"dynamodb.{os.environ['AWS_REGION']}.amazonaws.com"
# 接続は起動のあとに 1 回だけ作り、次の呼び出しでも使い回す。
connection = http.client.HTTPSConnection(HOST, timeout=2)


def _hmac(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signed_headers(host, body, now):
    # AWS の API に必要な署名（SigV4）を作る。認証情報は、Lambda が環境変数で渡すロールのもの。
    region = os.environ["AWS_REGION"]
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    day = stamp[:8]
    headers = {
        "content-type": "application/x-amz-json-1.0",
        "host": host,
        "x-amz-date": stamp,
        "x-amz-security-token": os.environ["AWS_SESSION_TOKEN"],
        "x-amz-target": "DynamoDB_20120810.GetItem",
    }
    names = ";".join(sorted(headers))
    # 1. 送る内容を、決められた形の文字列にまとめる。
    canonical = "\n".join(
        ["POST", "/", "", *(f"{name}:{headers[name]}" for name in sorted(headers)), "", names]
        + [hashlib.sha256(body.encode()).hexdigest()]
    )
    # 2. 日付、リージョン、サービスを含む文字列にする。
    scope = f"{day}/{region}/dynamodb/aws4_request"
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    # 3. シークレットキーから作った鍵で署名する。
    key = ("AWS4" + os.environ["AWS_SECRET_ACCESS_KEY"]).encode()
    for part in (day, region, "dynamodb", "aws4_request"):
        key = _hmac(key, part)
    signature = _hmac(key, text).hex()
    credential = f"{os.environ['AWS_ACCESS_KEY_ID']}/{scope}"
    headers["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={credential}, SignedHeaders={names}, Signature={signature}"
    )
    return headers


def get_item(table, key):
    # 強い整合性の読み取りで、直前の書き換えも反映された値を読む。
    body = json.dumps({"TableName": table, "Key": key, "ConsistentRead": True})
    for attempt in range(2):
        headers = signed_headers(HOST, body, datetime.datetime.now(datetime.UTC))
        try:
            connection.request("POST", "/", body, headers)
            response = connection.getresponse()
            payload = response.read()
            break
        except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
            # 使っていないあいだに切られた接続は、1 回だけ作り直す。
            connection.close()
            if attempt:
                raise
    if response.status != 200:
        raise RuntimeError(f"DynamoDB returned {response.status}")
    return json.loads(payload).get("Item")
