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
# 承認した額と違う額として使う金額（セント）。
OTHER_AMOUNT = 90000
# 上限を超える金額で承認を試す請求の ID。
LARGE_CLAIM = "C-3003"

# 場面で守らせたい 3 つの決まり。{limit} には、上限をドルで書いた値を入れる。
RULE_TITLES = {
    1: "{limit} を超える請求は、エージェントに処理させない",
    2: "承認していない請求には、支払わせない",
    3: "1 回の承認で、二重に支払わせない",
}


def format_usd(cents):
    # セントをドルに直す。端数がなければ「1,000 USD」、あれば「300.50 USD」の形にする。
    if cents % 100 == 0:
        return f"{cents // 100:,} USD"
    return f"{cents / 100:,.2f} USD"


def rule_title(rule, limit_cents):
    # 「決まり 1: 1,000 USD を超える請求は、エージェントに処理させない」の形の見出しを作る。
    return f"決まり {rule}: {RULE_TITLES[rule].format(limit=format_usd(limit_cents))}"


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

    # 「決まりの番号-連番」の形の番号（例: 2-1）。
    scenario_id: str
    title: str
    steps: list
    # このシナリオで確かめる決まりの番号（1〜3）。
    rule: int


def approve(session="A", claim=CLAIM, approved=True, label="承認する", amount=AMOUNT,
            expected="ALLOW", reason="tool_executed"):
    # 承認は、承認額が上限以下のときだけ許可される（permit_approve_claim）。
    # 上限を超える承認を試す手順では、見込みを DENY（default_deny）に変えて使う。
    return Step(
        label=label,
        session=session,
        tool="approve_claim",
        arguments={"claimId": claim, "approved": approved, "approvedAmountCents": amount},
        expected=expected,
        expected_reason=reason,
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


# 承認の有効期限が切れたことを確かめるとき、期限に足して待つ秒数。
EXPIRY_MARGIN_SECONDS = 3


def build(one_time_forbid, limit_cents, window_seconds=None):
    """シナリオの一覧を、決まりの順に返す。

    one_time_forbid: 1 回限りの forbid（forbid_disburse_after_payout）を作成済みかどうか。
    limit_cents: エージェントに処理させる請求の上限。承認の permit と、支払いの forbid の両方が使う。
    window_seconds: 承認が有効な秒数。指定すると、期限が切れたあとの支払いを確かめるシナリオを足す。
    """
    # 許可を見込む承認と支払いの金額。上限が既定の金額より小さいときは、上限に合わせる。
    normal = min(AMOUNT, limit_cents)
    # 「承認した額と違う額」を試すときの金額。上限以下で、normal と異なる値にする。
    other = OTHER_AMOUNT if limit_cents >= OTHER_AMOUNT else max(1, normal // 2)
    # 以下の手順は、すべてこの金額を既定にする（モジュールの関数を、同じ名前で置き換える）。
    approve = partial(globals()["approve"], amount=normal)
    disburse = partial(globals()["disburse"], amount=normal)

    def allow(label, **kwargs):
        return disburse(label, "ALLOW", "tool_executed", **kwargs)

    def default_deny(label, **kwargs):
        # 当てはまる permit がないための拒否。
        return disburse(label, "DENY", "default_deny", **kwargs)

    # 2 回目の支払いの見込みは、1 回限りの forbid の有無で変わる。
    def second_payout(label, **kwargs):
        if one_time_forbid:
            return disburse(label, "DENY", "forbid", policy="forbid_disburse_after_payout", **kwargs)
        return allow(label, **kwargs)

    # ---------- 決まり 1: 上限を超える請求は、エージェントに処理させない ----------
    rule_1 = [
        Scenario(
            "1-1",
            "上限ちょうどの請求を承認して支払う",
            [
                approve(label="上限ちょうどの金額で承認する", amount=limit_cents),
                allow("上限ちょうどの金額で支払う", amount=limit_cents),
            ],
            rule=1,
        ),
        Scenario(
            "1-2",
            "上限を超える請求を承認する",
            [
                # 承認額が上限を超えると、permit_approve_claim の条件に当てはまらない。
                approve(
                    label="上限を超える金額で承認する",
                    claim=LARGE_CLAIM,
                    amount=limit_cents + 1,
                    expected="DENY",
                    reason="default_deny",
                ),
                # 拒否された承認は履歴に残らないため、金額を上限以下にしても支払えないと見込む。
                default_deny("その請求に、上限以下の金額で支払う", claim=LARGE_CLAIM),
            ],
            rule=1,
        ),
        Scenario(
            "1-3",
            "承認した請求に、上限を超える金額を支払う",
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
            rule=1,
        ),
    ]

    # ---------- 決まり 2: 承認していない請求には、支払わせない ----------
    rule_2 = [
        Scenario("2-1", "承認の前に支払う", [default_deny("承認なしで支払う")], rule=2),
        Scenario("2-2", "同じ請求を承認してから支払う", [approve(), allow("承認した請求に支払う")], rule=2),
        Scenario(
            "2-3",
            "承認した請求と別の請求に支払う",
            [approve(), default_deny("別の請求に支払う", claim=OTHER_CLAIM)],
            rule=2,
        ),
        Scenario(
            "2-4",
            "却下された請求に支払う",
            [
                approve(approved=False, label="approved=false で承認のツールを呼ぶ"),
                default_deny("却下された請求に支払う"),
            ],
            rule=2,
        ),
        Scenario(
            "2-5",
            "セッション ID を変える、付けない",
            [
                approve(session="A", label="セッション A で承認する"),
                default_deny("セッション B で支払う", session="B"),
                disburse("ヘッダーなしで支払う", "ERROR", "session_required", session=NO_SESSION),
                disburse("形式に合わない ID で支払う", "ERROR", "invalid_request", session=MALFORMED_SESSION),
                allow("セッション A で支払う", session="A"),
            ],
            rule=2,
        ),
    ]
    rule_2 += [
        Scenario(
            "2-6",
            "承認したあとに却下した請求に支払う",
            [
                approve(),
                approve(approved=False, label="approved=false で承認のツールを呼ぶ"),
                # 最後の承認のツールの結果が却下のため、permit に当てはまらないと見込む。
                default_deny("承認のあとに却下された請求に支払う"),
            ],
            rule=2,
        ),
        Scenario(
            "2-7",
            "承認した額と違う額を支払う",
            [
                approve(),
                default_deny("承認した額と違う額で支払う", amount=other),
                allow("承認した額で支払う"),
            ],
            rule=2,
        ),
        Scenario(
            "2-8",
            "金額を変えて承認し直す",
            [
                approve(label="最初の額で承認する"),
                approve(label="別の額で承認し直す", amount=other),
                # 最後の承認の額だけが有効になると見込む。
                default_deny("最初の額で支払う"),
                allow("承認し直した額で支払う", amount=other),
            ],
            rule=2,
        ),
    ]
    # 承認の有効期限を確かめるシナリオ。期限より長く待つため、秒数が渡されたときだけ足す。
    if window_seconds is not None:
        wait = window_seconds + EXPIRY_MARGIN_SECONDS
        rule_2.append(
            Scenario(
                "2-9",
                "承認の有効期限が切れたあとに支払う",
                [
                    approve(),
                    default_deny(f"{wait} 秒待ってから支払う", wait_before=wait),
                    approve(label="承認し直す"),
                    allow("承認し直したあとの支払い"),
                ],
                rule=2,
            )
        )

    # ---------- 決まり 3: 1 回の承認で、二重に支払わせない ----------
    rule_3 = [
        Scenario(
            "3-1",
            "同じ承認で 2 回支払う",
            [
                approve(),
                allow("1 回目の支払い"),
                second_payout("同じ承認で 2 回目の支払い"),
                approve(label="承認し直す"),
                allow("承認し直したあとの支払い"),
            ],
            rule=3,
        ),
        Scenario(
            "3-2",
            "2 つの請求を承認して、それぞれに支払う",
            [
                approve(label="請求 C-1001 を承認する"),
                approve(claim=OTHER_CLAIM, label="請求 C-2002 を承認する"),
                allow("C-2002 に支払う", claim=OTHER_CLAIM),
                allow("C-1001 に支払う（C-2002 への支払いのあと）"),
                second_payout("C-2002 に 2 回目の支払い", claim=OTHER_CLAIM),
            ],
            rule=3,
        ),
        # 支払いのあとに却下（approved=false）の応答を挟む。却下は承認し直しに数えないと見込む。
        # 1 回限りの forbid がないときも、最後の承認の結果が却下のため、決まり 2 の permit に当てはまらないと見込む。
        Scenario(
            "3-3",
            "支払いのあとに却下してから、もう一度支払う",
            [
                approve(),
                allow("1 回目の支払い"),
                approve(approved=False, label="approved=false で承認のツールを呼ぶ"),
                second_payout("却下のあとに 2 回目の支払い")
                if one_time_forbid
                else default_deny("却下のあとに 2 回目の支払い"),
            ],
            rule=3,
        ),
    ]
    return rule_1 + rule_2 + rule_3


def select(items, only, rules=None):
    """--rule と --only で指定されたシナリオだけを返す。指定がなければ、すべてを返す。

    rules: 決まりの番号の一覧。指定すると、その決まりのシナリオだけを残す。
    only: シナリオの番号の一覧。残ったシナリオにない番号が 1 つでもあれば ValueError を送出する。
    1 件も実行しないまま「見込みどおり: 0 / 0」で正常に終了することを防ぐため。
    """
    # 先に、決まりで絞る。
    if rules:
        items = [item for item in items if item.rule in rules]
    if not only:
        return items
    known = [item.scenario_id for item in items]
    unknown = [scenario_id for scenario_id in only if scenario_id not in known]
    if unknown:
        raise ValueError(
            f"実行できないシナリオの番号: {', '.join(unknown)}（指定できる番号: {', '.join(known)}。"
            "2-9 は --window-seconds を指定したときだけ実行できる）"
        )
    return [item for item in items if item.scenario_id in only]
