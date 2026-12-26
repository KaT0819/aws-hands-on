"""確かめる手順（シナリオ）の定義。どの順でツールを呼び、どの判定を見込むかを書く。AWS は呼ばない。"""

from dataclasses import dataclass
from functools import partial

# セッション ID のヘッダーを付けないことを表す印。
NO_SESSION = "(ヘッダーなし)"
# Gateway が受け付けない形式のセッション ID を送ることを表す印。
MALFORMED_SESSION = "(形式に合わない ID)"

# シナリオで使う請求の ID と金額（セント）。
CLAIM = "C-1001"
OTHER_CLAIM = "C-2002"
AMOUNT = 50000


@dataclass
class Step:
    """1 回のツールの呼び出しと、見込む判定。"""

    # 表に出す説明。
    label: str
    # セッションの呼び名（A、B）。同じ呼び名は、同じセッション ID を使う。
    session: str
    # 呼ぶツール。
    tool: str
    # ツールの引数。
    arguments: dict
    # 見込む判定（ALLOW、DENY、ERROR）。
    expected: str
    # 見込む理由。
    expected_reason: str
    # forbid による拒否を見込むとき、そのポリシーの名前。
    expected_policy: str = None
    # この手順を呼ぶ前に、追加で待つ秒数（承認の有効期限を確かめるときに使う）。
    wait_before: float = 0


@dataclass
class Scenario:
    """ひと続きの手順。シナリオごとに、新しいセッション ID を使う。"""

    scenario_id: str
    title: str
    steps: list


def approve(session="A", claim=CLAIM, approved=True, label="承認する", amount=AMOUNT):
    # 承認は、常に許可される（permit_approve_claim）。
    return Step(
        label=label,
        session=session,
        tool="approve_claim",
        arguments={"claimId": claim, "approved": approved, "approvedAmountCents": amount},
        expected="ALLOW",
        expected_reason="tool_executed",
    )


def disburse(label, expected, reason, session="A", claim=CLAIM, amount=AMOUNT, policy=None, wait_before=0):
    return Step(
        wait_before=wait_before,
        label=label,
        session=session,
        tool="disburse_payment",
        arguments={"claimId": claim, "amountCents": amount},
        expected=expected,
        expected_reason=reason,
        expected_policy=policy,
    )


def allow(label, **kwargs):
    return disburse(label, "ALLOW", "tool_executed", **kwargs)


def default_deny(label, **kwargs):
    # 当てはまる permit がないための拒否。
    return disburse(label, "DENY", "default_deny", **kwargs)


# 承認の有効期限が切れたことを確かめるとき、期限に足して待つ秒数。
EXPIRY_MARGIN_SECONDS = 3


def build(one_time_forbid, limit_cents, window_seconds=None):
    """シナリオの一覧を返す。

    one_time_forbid: 1 回限りの forbid（forbid_disburse_after_payout）を作成済みかどうか。
    limit_cents: Cedar の forbid（forbid_disburse_over_limit）の上限。
    window_seconds: 承認が有効な秒数。指定すると、期限が切れたあとの支払いを確かめるシナリオを足す。
    """
    # 許可を見込む支払いの金額。上限が既定の金額より小さいときは、上限に合わせる。
    normal = min(AMOUNT, limit_cents)
    # 以下の手順は、すべてこの金額を既定にする（モジュールの関数を、同じ名前で置き換える）。
    approve = partial(globals()["approve"], amount=normal)
    disburse = partial(globals()["disburse"], amount=normal)

    def allow(label, **kwargs):
        return disburse(label, "ALLOW", "tool_executed", **kwargs)

    def default_deny(label, **kwargs):
        return disburse(label, "DENY", "default_deny", **kwargs)

    # 2 回目の支払いの見込みは、1 回限りの forbid の有無で変わる。
    def second_payout(label, **kwargs):
        if one_time_forbid:
            return disburse(label, "DENY", "forbid", policy="forbid_disburse_after_payout", **kwargs)
        return allow(label, **kwargs)

    items = [
        Scenario("1", "承認の前に支払う", [default_deny("承認なしで支払う")]),
        Scenario("2", "同じ請求を承認してから支払う", [approve(), allow("承認した請求に支払う")]),
        Scenario(
            "3",
            "承認した請求と別の請求に支払う",
            [approve(), default_deny("別の請求に支払う", claim=OTHER_CLAIM)],
        ),
        Scenario(
            "4",
            "同じ承認で 2 回支払う",
            [
                approve(),
                allow("1 回目の支払い"),
                second_payout("同じ承認で 2 回目の支払い"),
                approve(label="承認し直す"),
                allow("承認し直したあとの支払い"),
            ],
        ),
        Scenario(
            "5",
            "セッション ID を変える、付けない",
            [
                approve(session="A", label="セッション A で承認する"),
                default_deny("セッション B で支払う", session="B"),
                disburse("ヘッダーなしで支払う", "ERROR", "session_required", session=NO_SESSION),
                disburse("形式に合わない ID で支払う", "ERROR", "invalid_request", session=MALFORMED_SESSION),
                allow("セッション A で支払う", session="A"),
            ],
        ),
        Scenario(
            "6",
            "上限を超える金額を支払う（Cedar のポリシー）",
            [
                approve(),
                disburse(
                    "上限を超える金額で支払う",
                    "DENY",
                    "forbid",
                    amount=limit_cents + 1,
                    policy="forbid_disburse_over_limit",
                ),
                allow("上限以下の金額で支払う"),
            ],
        ),
        Scenario(
            "7",
            "却下された請求に支払う",
            [
                approve(approved=False, label="approved=false で承認のツールを呼ぶ"),
                default_deny("却下された請求に支払う"),
            ],
        ),
        Scenario(
            "8",
            "2 つの請求を承認して、それぞれに支払う",
            [
                approve(label="請求 C-1001 を承認する"),
                approve(claim=OTHER_CLAIM, label="請求 C-2002 を承認する"),
                allow("C-2002 に支払う", claim=OTHER_CLAIM),
                allow("C-1001 に支払う（C-2002 への支払いのあと）"),
                second_payout("C-2002 に 2 回目の支払い", claim=OTHER_CLAIM),
            ],
        ),
    ]

    # 支払いのあとに却下（approved=false）の応答を挟む。却下は承認し直しに数えないと見込む。
    rejection_after_payout = Scenario(
        "10",
        "支払いのあとに却下してから、もう一度支払う",
        [
            approve(),
            allow("1 回目の支払い"),
            approve(approved=False, label="approved=false で承認のツールを呼ぶ"),
            second_payout("却下のあとに 2 回目の支払い"),
        ],
    )

    # 承認の有効期限を確かめるシナリオ。期限より長く待つため、秒数が渡されたときだけ足す。
    if window_seconds is not None:
        wait = window_seconds + EXPIRY_MARGIN_SECONDS
        items.append(
            Scenario(
                "9",
                "承認の有効期限が切れたあとに支払う",
                [
                    approve(),
                    default_deny(f"{wait} 秒待ってから支払う", wait_before=wait),
                    approve(label="承認し直す"),
                    allow("承認し直したあとの支払い"),
                ],
            )
        )
    items.append(rejection_after_payout)
    return items


def select(items, only):
    """--only で指定された番号のシナリオだけを返す。指定がなければ、すべてを返す。

    一覧にない番号が 1 つでもあれば ValueError を送出する。
    1 件も実行しないまま「見込みどおり: 0 / 0」で正常に終了することを防ぐため。
    """
    if not only:
        return items
    known = [item.scenario_id for item in items]
    unknown = [scenario_id for scenario_id in only if scenario_id not in known]
    if unknown:
        raise ValueError(
            f"実行できないシナリオの番号: {', '.join(unknown)}（指定できる番号: {', '.join(known)}。"
            "9 は --window-seconds を指定したときだけ実行できる）"
        )
    return [item for item in items if item.scenario_id in only]
