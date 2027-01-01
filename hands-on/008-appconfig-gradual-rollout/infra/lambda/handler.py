"""注文の割引を計算する Lambda の関数。

新しい割引の計算を使うかどうかを、AWS AppConfig のフィーチャーフラグで切り替える。
フラグの値は、Lambda 拡張として動く AppConfig Agent（localhost:2772）から受け取る。
"""

import json
import os
import time
import uuid
from urllib.request import Request, urlopen

# 関数と同じ実行環境で動く AppConfig Agent の接続先。
AGENT_URL = "http://localhost:2772"
# AppConfig の名前。Terraform が環境変数で渡す。
APPLICATION = os.environ.get("APPCONFIG_APPLICATION", "hands-on-008-shop")
ENVIRONMENT = os.environ.get("APPCONFIG_ENVIRONMENT", "prod")
PROFILE = os.environ.get("APPCONFIG_PROFILE", "order-flags")
# 新しい計算を切り替えるフラグの名前。
FLAG = "new_discount"

# これまでの計算で使う、全員一律の割引率（%）。
OLD_DISCOUNT_PERCENT = 3
# 在庫の確認や決済にかかる時間の代わりに待つ秒数。
PROCESSING_SECONDS = float(os.environ.get("PROCESSING_SECONDS", "0.25"))

# 実行環境の ID。読み込み時に 1 回だけ作るため、同じ実行環境が処理した注文では同じ値になる。
EXECUTION_ENVIRONMENT_ID = uuid.uuid4().hex[:8]


def fetch_flag(user_id, use_entity_id, rollout_name=None):
    # フラグ 1 つだけを取り出す URL を組み立てる。
    url = f"{AGENT_URL}/applications/{APPLICATION}/environments/{ENVIRONMENT}/configurations/{PROFILE}?flag={FLAG}"
    request = Request(url)
    if use_entity_id:
        # 人の ID を渡す。公開の途中で、新旧どちらの設定を返すかを、Agent が人ごとに決めるようになる。
        # 公開の名前があれば、前に付ける。名前を変えると、先に新しい設定が届く人の組み合わせが変わる。
        request.add_header("Entity-Id", f"{rollout_name}:{user_id}" if rollout_name else user_id)
    with urlopen(request, timeout=5) as response:
        # 返された設定の版は、ヘッダーに入っている。
        return json.load(response), response.headers.get("Configuration-Version")


def discount_percent(rank, flag):
    # フラグがオフなら、これまでの一律の割引率を使う。
    if not flag["enabled"]:
        return "old", OLD_DISCOUNT_PERCENT
    # フラグがオンなら、会員ランクごとの割引率を、フラグの属性から読む。
    # 属性にないランクの注文は、ここで KeyError になる（不具合のある設定では、ゲストの割引率がない）。
    return "new", flag[f"{rank}_percent"]


def lambda_handler(event, context):
    # 割引の計算のほかにかかる処理の時間を模擬する。
    time.sleep(PROCESSING_SECONDS)
    # この注文に使う設定を受け取る。
    flag, version = fetch_flag(event["userId"], event.get("useEntityId", True), event.get("rolloutName"))
    # 新旧どちらかの計算で、割引額を出す。
    calculation, percent = discount_percent(event["rank"], flag)
    return {
        "userId": event["userId"],
        "calculation": calculation,
        "discount": event["amount"] * percent // 100,
        "configVersion": version,
        "environmentId": EXECUTION_ENVIRONMENT_ID,
    }
