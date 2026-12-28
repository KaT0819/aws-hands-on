"""このハンズオンの費用を、呼び出しの回数から計算する。AWS は呼ばない。"""

# Gateway の API の呼び出し（InvokeTool など）。1,000 回あたり 0.005 USD。
GATEWAY_USD_PER_1000_INVOCATIONS = 0.005
# Policy in AgentCore の認可の判定。1 回あたり 0.000025 USD。
POLICY_USD_PER_AUTHORIZATION = 0.000025


def estimate(gateway_invocations, authorization_requests):
    # 負の回数は、入力の誤りとして扱う。
    if gateway_invocations < 0 or authorization_requests < 0:
        raise ValueError("counts must be zero or positive")
    # サービスごとの費用を計算する。
    gateway_usd = gateway_invocations / 1000 * GATEWAY_USD_PER_1000_INVOCATIONS
    policy_usd = authorization_requests * POLICY_USD_PER_AUTHORIZATION
    # 内訳と合計を返す。
    return {"gateway_usd": gateway_usd, "policy_usd": policy_usd, "total_usd": gateway_usd + policy_usd}
