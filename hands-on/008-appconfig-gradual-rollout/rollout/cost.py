"""このハンズオンの費用を、呼び出しの回数から計算する。AWS は呼ばない。"""

# Lambda（ARM64）。要求 100 万件あたり 0.20 USD と、1 GB 秒あたりの単価。
LAMBDA_USD_PER_MILLION_REQUESTS = 0.20
LAMBDA_USD_PER_GB_SECOND = 0.0000133334
# AppConfig。設定の問い合わせ 1 回と、設定の受け取り 1 回の単価。
APPCONFIG_USD_PER_REQUEST = 0.0000002
APPCONFIG_USD_PER_RECEIVED = 0.0008


def estimate(invocations, average_seconds, memory_mb, config_requests, configs_received):
    # 負の値は、入力の誤りとして扱う。
    if min(invocations, average_seconds, memory_mb, config_requests, configs_received) < 0:
        raise ValueError("counts must be zero or positive")
    # Lambda は、要求の件数と、実行時間 × メモリの量で決まる。
    lambda_usd = (invocations / 1_000_000 * LAMBDA_USD_PER_MILLION_REQUESTS
                  + invocations * average_seconds * memory_mb / 1024 * LAMBDA_USD_PER_GB_SECOND)
    # AppConfig は、問い合わせの回数と、新しい設定を受け取った回数で決まる。
    appconfig_usd = config_requests * APPCONFIG_USD_PER_REQUEST + configs_received * APPCONFIG_USD_PER_RECEIVED
    return {"lambda_usd": lambda_usd, "appconfig_usd": appconfig_usd, "total_usd": lambda_usd + appconfig_usd}
