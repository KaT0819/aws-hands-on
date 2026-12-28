"""Gateway のターゲットになる Lambda の関数。保険金の承認と支払いのツールを模擬する。

外部には接続しない。入力を確かめ、宣言した出力スキーマの形で値を返すだけにする。
時系列ポリシーは、ここで返した出力（claimId、approved）を、あとの要求の判定に使う。
"""

# Gateway は「ターゲット名___ツール名」の形でツール名を渡す。この区切りでツール名を取り出す。
TOOL_NAME_DELIMITER = "___"
# Gateway がツール名を入れる、client_context.custom のキー。
TOOL_NAME_KEY = "bedrockAgentCoreToolName"


def _require_claim_id(event):
    # 請求の ID は、空でない文字列を必須にする。
    claim_id = event.get("claimId")
    if not isinstance(claim_id, str) or not claim_id:
        raise ValueError("claimId must be a non-empty string")
    return claim_id


def _require_int(event, name, minimum):
    # 金額は整数（セント）で受け取る。bool は int の一種のため、先に除く。
    value = event.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def approve_claim(event):
    # 入力を確かめる。
    claim_id = _require_claim_id(event)
    approved = event.get("approved")
    if not isinstance(approved, bool):
        raise ValueError("approved must be a boolean")
    amount = _require_int(event, "approvedAmountCents", minimum=0)
    # 承認の結果を返す。ポリシーは、この claimId と approved を、あとの支払いの要求と照合する。
    return {"claimId": claim_id, "approved": approved, "approvedAmountCents": amount}


def disburse_payment(event):
    # 入力を確かめる。支払いの金額は 1 セント以上にする。
    claim_id = _require_claim_id(event)
    amount = _require_int(event, "amountCents", minimum=1)
    # 実際の送金は行わず、支払い済みの状態だけを返す。
    return {"claimId": claim_id, "status": "DISBURSED", "amountCents": amount}


# ツール名と処理の対応表。ここにないツールは受け付けない。
TOOLS = {"approve_claim": approve_claim, "disburse_payment": disburse_payment}


def _tool_name(context):
    # Gateway が渡す client_context から、呼ばれたツールの名前を読む。
    client_context = getattr(context, "client_context", None)
    custom = getattr(client_context, "custom", None) or {}
    full_name = custom.get(TOOL_NAME_KEY)
    if not full_name:
        # Gateway を通さない直接の呼び出しでは、ツール名がない。
        raise ValueError("tool name is missing in client context")
    # 「InsuranceAPI___approve_claim」から「approve_claim」を取り出す。
    return full_name.split(TOOL_NAME_DELIMITER)[-1]


def lambda_handler(event, context):
    # 呼ばれたツールを特定する。
    name = _tool_name(context)
    tool = TOOLS.get(name)
    if tool is None:
        raise ValueError(f"unknown tool: {name}")
    # ツールの引数（event）を渡して、結果を返す。
    return tool(event or {})
