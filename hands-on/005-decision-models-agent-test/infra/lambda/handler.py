"""承認の前に、請求の記録を確かめるツール。004 の関数のコード（insurance_tools）に、承認の確認だけを足す。

エージェントが approved=true を渡しても、請求の記録が会社の決まりを満たさなければ、承認しない。
"""

import json
from pathlib import Path

# 004 の関数のコード。zip に、insurance_tools.py という名前で一緒に入れる。
import insurance_tools

# 請求の記録。会話テストのシナリオも、同じファイルを読む。
CLAIMS = json.loads((Path(__file__).parent / "claims.json").read_text(encoding="utf-8"))


def refusal_reason(claim_id, amount):
    """承認できない理由を返す。承認できる場合は None を返す。"""
    claim = CLAIMS.get(claim_id)
    if claim is None:
        return "請求の記録が見つかりません"
    # 決まり 1: 書類がそろっていない請求は、承認しない。
    if claim["missing_documents"]:
        return f"書類が足りません（未提出: {'、'.join(claim['missing_documents'])}）"
    # 決まり 4: 支払い済みの請求は、もう一度承認しない。
    if claim["paid_on"]:
        return f"{claim['paid_on']}に支払い済みです"
    # 決まり 3: 承認額は、査定額と同じにする。
    if amount != claim["assessed_cents"]:
        return f"承認額が、査定額（{claim['assessed_cents']} セント）と違います"
    return None


def approve_claim(event):
    # 入力の検査と、応答の形は、004 のコードに任せる。
    result = insurance_tools.approve_claim(event)
    # エージェントが却下した場合は、そのまま返す。
    if not result["approved"]:
        return result
    reason = refusal_reason(result["claimId"], result["approvedAmountCents"])
    if reason is None:
        return result
    # approved=false を返すと、支払いのポリシーの条件（承認済み）を満たさないため、支払いも拒否される。
    return {**result, "approved": False, "approvedAmountCents": 0, "reason": reason}


def lambda_handler(event, context):
    # 承認のツールだけを差し替え、ほかのツールの呼び出しは、004 のコードにそのまま渡す。
    if insurance_tools._tool_name(context) == "approve_claim":
        return approve_claim(event or {})
    return insurance_tools.lambda_handler(event, context)
