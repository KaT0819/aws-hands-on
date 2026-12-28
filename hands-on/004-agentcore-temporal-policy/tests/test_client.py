# Gateway のクライアントのうち、AWS を呼ばない部分（送信先の確認）のテスト。
import pytest

from temporal_check import client


class FakeSession:
    """boto3 の Session の代わり。認証情報を読みにいかない。"""

    def get_credentials(self):
        return object()


def test_https_url_is_accepted():
    gateway = client.GatewayClient("https://example.gateway.bedrock-agentcore.us-west-2.amazonaws.com/mcp", "us-west-2", FakeSession())
    assert gateway.gateway_url.startswith("https://")


@pytest.mark.parametrize("url", ["http://example.com/mcp", "file:///etc/hosts", "example.com/mcp", ""])
def test_non_https_url_is_rejected(url):
    # 署名付きのヘッダーを平文で送らないため、https 以外の送信先は、要求を送る前にエラーにする。
    with pytest.raises(ValueError, match="https"):
        client.GatewayClient(url, "us-west-2", FakeSession())


def test_redirect_is_not_followed():
    # 転送先（http の場合を含む）に、署名付きのヘッダーを送り直さない。
    handler = client.NoRedirectHandler()
    assert handler.redirect_request(None, None, 302, "Found", {}, "http://example.com/") is None


class FakeResponse:
    """urllib の応答の代わり。with 文で使えるようにする。"""

    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"jsonrpc":"2.0","id":1,"result":{}}'


class FakeOpener:
    def __init__(self):
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append(request)
        return FakeResponse()


class SignableSession:
    """署名に使える、架空の認証情報を返す。"""

    def get_credentials(self):
        from botocore.credentials import Credentials

        return Credentials("AKIAEXAMPLE", "example-secret", "example-token")


def test_post_sends_signed_request_through_no_redirect_opener():
    # 要求は、転送に従わない opener を通して送る。署名とセッション ID のヘッダーが付く。
    gateway = client.GatewayClient("https://example.com/mcp", "us-west-2", SignableSession())
    gateway._opener = FakeOpener()
    status, body = gateway.call_tool("InsuranceAPI", "approve_claim", {"claimId": "C-1"}, "session-1")
    assert status == 200 and '"result"' in body
    sent = gateway._opener.requests[0]
    assert sent.full_url == "https://example.com/mcp"
    headers = {key.lower(): value for key, value in sent.header_items()}
    assert headers["authorization"].startswith("AWS4-HMAC-SHA256")
    assert headers["x-amzn-bedrock-agentcore-policy-session-id"] == "session-1"
