"""コンテナの中で S3 のオブジェクトを読み、結果を辞書にまとめる処理のテスト。"""

import io

from botocore.exceptions import ClientError, EndpointConnectionError

import s3_check


class FakeS3:
    """get_object だけを持つ、S3 クライアントの代わり。"""

    def __init__(self, body=None, error=None):
        self._body = body
        self._error = error
        self.calls = []

    def get_object(self, Bucket, Key):
        # 呼ばれた引数を記録する。
        self.calls.append((Bucket, Key))
        if self._error is not None:
            raise self._error
        return {"Body": io.BytesIO(self._body)}


class FakeSts:
    """get_caller_identity だけを持つ、STS クライアントの代わり。"""

    def __init__(self, arn=None, error=None):
        self._arn = arn
        self._error = error

    def get_caller_identity(self):
        if self._error is not None:
            raise self._error
        return {"Arn": self._arn}


def _denied():
    return ClientError({"Error": {"Code": "AccessDenied", "Message": "explicit deny in a resource-based policy"}}, "GetObject")


def test_read_returns_body_when_allowed():
    client = FakeS3(body="hello\n".encode())
    assert s3_check.read_object(client, "b", "k") == {"allowed": True, "body": "hello", "error_code": None, "error_message": None}
    assert client.calls == [("b", "k")]


def test_read_returns_error_code_and_message_when_denied():
    result = s3_check.read_object(FakeS3(error=_denied()), "b", "k")
    assert result == {
        "allowed": False,
        "body": None,
        "error_code": "AccessDenied",
        "error_message": "explicit deny in a resource-based policy",
    }


def test_read_reports_non_client_errors_by_class_name():
    result = s3_check.read_object(FakeS3(error=EndpointConnectionError(endpoint_url="https://x")), "b", "k")
    assert result["allowed"] is False
    assert result["error_code"] == "EndpointConnectionError"


def test_caller_arn_is_returned():
    assert s3_check.caller_arn(FakeSts(arn="arn:aws:sts::111122223333:assumed-role/r/s")) == "arn:aws:sts::111122223333:assumed-role/r/s"


def test_caller_arn_reports_error_instead_of_raising():
    assert s3_check.caller_arn(FakeSts(error=_denied())) == "ERROR: AccessDenied"


def test_check_combines_caller_and_read():
    result = s3_check.check(FakeS3(body=b"x"), FakeSts(arn="arn"), "b", "k")
    assert result == {"caller": "arn", "allowed": True, "body": "x", "error_code": None, "error_message": None}


def test_caller_arn_reports_non_client_errors_by_class_name():
    # 認証情報が見つからない場合など、AWS の応答がないエラーでも、例外を外に出さない。
    assert s3_check.caller_arn(FakeSts(error=EndpointConnectionError(endpoint_url="https://x"))) == "ERROR: EndpointConnectionError"
