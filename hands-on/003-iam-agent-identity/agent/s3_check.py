"""S3 のオブジェクトを読み、許可されたか拒否されたかを辞書にまとめる。コンテナの中で使う。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 型の注釈に使う。
from typing import Any

# boto3 が返すエラーの型。
from botocore.exceptions import ClientError


def read_object(s3_client: Any, bucket: str, key: str) -> dict:
    """オブジェクトを 1 つ読む。拒否やエラーは例外にせず、結果として返す。"""
    try:
        # 読めた場合は、中身を文字列にして返す（末尾の改行は除く）。
        body = s3_client.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8").strip()
        return {"allowed": True, "body": body, "error_code": None, "error_message": None}
    except ClientError as error:
        # AWS が返したエラー（AccessDenied など）は、コードと文面をそのまま返す。
        detail = error.response.get("Error", {})
        return {"allowed": False, "body": None, "error_code": detail.get("Code"), "error_message": detail.get("Message")}
    except Exception as error:
        # 接続の失敗など、AWS の応答がないエラーは、例外の型の名前をコードの代わりにする。
        return {"allowed": False, "body": None, "error_code": type(error).__name__, "error_message": str(error)}


def caller_arn(sts_client: Any) -> str:
    """この認証情報がどのロールのセッションかを、STS に問い合わせて返す。"""
    try:
        return sts_client.get_caller_identity()["Arn"]
    except ClientError as error:
        # 問い合わせに失敗しても、S3 の読み取りの結果は返せるように、文字列にして返す。
        return f"ERROR: {error.response.get('Error', {}).get('Code')}"
    except Exception as error:
        # 認証情報が見つからない場合など、AWS の応答がないエラーは、例外の型の名前を返す。
        return f"ERROR: {type(error).__name__}"


def check(s3_client: Any, sts_client: Any, bucket: str, key: str) -> dict:
    """呼び出し元の ARN と、オブジェクトの読み取りの結果を 1 つの辞書にまとめる。"""
    return {"caller": caller_arn(sts_client), **read_object(s3_client, bucket, key)}
