"""Gateway に、SigV4 で署名した HTTP の要求を送る。このファイルだけが AWS を呼ぶ。"""

import json
import urllib.error
import urllib.parse
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from temporal_check import mcp

# Gateway の SigV4 の署名に使うサービス名。
SIGNING_SERVICE = "bedrock-agentcore"


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """転送（3xx）に従わない。転送先に、署名付きのヘッダーを送り直さないため。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # None を返すと、urllib は転送せず、3xx を HTTPError として扱う。
        return None


class GatewayClient:
    """Gateway の MCP のエンドポイントを呼ぶクライアント。"""

    def __init__(self, gateway_url, region, session=None, timeout=30):
        # 署名のヘッダーと一時的な認証情報のトークンを平文で送らないため、https 以外の送信先は受け付けない。
        if urllib.parse.urlsplit(gateway_url or "").scheme != "https":
            raise ValueError(f"Gateway の URL は https:// で始まる必要があります: {gateway_url!r}")
        self.gateway_url = gateway_url
        # 転送に従わない設定で、要求を送る。
        self._opener = urllib.request.build_opener(NoRedirectHandler)
        self.region = region
        self.timeout = timeout
        # 認証情報は、環境変数 AWS_PROFILE などから boto3 が読む。
        self._credentials = (session or boto3.Session()).get_credentials()
        # JSON-RPC の id に使う連番。
        self._request_id = 0

    def call_tool(self, target, tool, arguments, session_id):
        # tools/call の本文とヘッダーを組み立てる。
        self._request_id += 1
        body = mcp.build_tool_call(target, tool, arguments, self._request_id)
        return self.post(body, mcp.build_headers(session_id))

    def post(self, body, headers):
        data = json.dumps(body).encode("utf-8")
        # 本文とヘッダーに SigV4 の署名を付ける。セッション ID のヘッダーも署名の対象になる。
        request = AWSRequest(method="POST", url=self.gateway_url, data=data, headers=headers)
        SigV4Auth(self._credentials.get_frozen_credentials(), SIGNING_SERVICE, self.region).add_auth(request)
        http_request = urllib.request.Request(
            self.gateway_url, data=data, headers=dict(request.headers), method="POST"
        )
        try:
            # 2xx の応答を読む。
            with self._opener.open(http_request, timeout=self.timeout) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            # 3xx、4xx、5xx は例外になる。判定に使うため、状態コードと本文を同じ形で返す。
            return error.code, error.read().decode("utf-8")
