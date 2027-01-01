"""見積もりの見本に使う、最小の Lambda の関数。デプロイはしない。"""


def handler(event, context):
    # 受け取ったことだけを返す。
    return {"statusCode": 200, "body": "ok"}
