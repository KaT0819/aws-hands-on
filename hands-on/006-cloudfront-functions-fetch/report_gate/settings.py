# 環境変数から、呼び出し先とリソースの名前を受け取る。
import os


def required(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"環境変数 {name} がありません。README の「2. リソースを作る」を参照してください。")
    return value


def stores():
    # 契約の状態を書く 2 つの置き場所。AWS を呼ぶときだけ boto3 を読み込む。
    import boto3

    from .contracts import Dynamo, KeyValueStore

    return {
        "dynamodb": Dynamo(boto3.client("dynamodb", region_name=required("AWS_REGION")), required("TABLE_NAME")),
        "kvs": KeyValueStore(boto3.client("cloudfront-keyvaluestore", region_name="us-east-1"), required("KVS_ARN")),
    }
