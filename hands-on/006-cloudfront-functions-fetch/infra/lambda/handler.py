# 契約の状態を確認する Lambda の関数。CloudFront の関数だけが、関数 URL から呼ぶ。
import base64
import json
import os
import re
import time

import dynamo

# 契約の状態を置いた DynamoDB のテーブルの名前。
TABLE_NAME = os.environ["TABLE_NAME"]
# 失敗したときの動きを試すための設定。true のときだけ、項目の fault の値に従ってエラーや遅延を起こす。
ALLOW_FAULTS = os.environ.get("ALLOW_FAULTS") == "true"
# SHA-256 の 16 進数の形。
VIEWER_PATTERN = re.compile(r"[0-9a-f]{64}")


def read_contract(viewer):
    return dynamo.get_item(TABLE_NAME, {"viewer": {"S": viewer}})


def parse_viewer(event):
    # 本文から、閲覧者の Cookie のハッシュ値を取り出す。形が違えば None を返す。
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw)
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    viewer = body.get("viewer") if isinstance(body, dict) else None
    if isinstance(viewer, str) and VIEWER_PATTERN.fullmatch(viewer):
        return viewer
    return None


def respond(status, payload):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def lambda_handler(event, _context):
    # 決めたパスとメソッド以外は受け付けない。
    method = event["requestContext"]["http"]["method"]
    if (method, event["rawPath"]) != ("POST", "/v1/check"):
        return respond(404, {"error": "not found"})

    viewer = parse_viewer(event)
    if viewer is None:
        return respond(200, {"allowed": False})

    # 読み取りに失敗した場合は、例外のまま終わらせる。CloudFront の関数の側で「確認できない」になる。
    item = read_contract(viewer) or {}
    if ALLOW_FAULTS:
        inject_fault(item.get("fault", {}).get("S"))
    # 契約中と書かれている場合だけ許可する。
    return respond(200, {"allowed": item.get("status", {}).get("S") == "active"})


def inject_fault(fault):
    # 確認先が止まった場合と、遅くなった場合を再現する。
    if fault == "error":
        raise RuntimeError("fault injection")
    if fault == "slow":
        time.sleep(2)
