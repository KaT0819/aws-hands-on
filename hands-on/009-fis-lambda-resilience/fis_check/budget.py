# 実験のアクションの分数を数え、決めた上限を超えないようにする。
import math
import re

# このハンズオンで使うアクションの上限（分）。1 分につき 0.10 USD かかる。
LIMIT_MINUTES = 30


def action_minutes(start, end):
    """アクションが動いていた時間を、最も近い分に丸める（料金の数え方と同じ）。1 分より短ければ 1 分とする。"""
    # round() は 0.5 を偶数に寄せるため、0.5 を足して切り捨てる。
    return max(1, math.floor((end - start).total_seconds() / 60 + 0.5))


def parse_duration_minutes(duration):
    """テンプレートの長さ（PT3M、PT90S）を、分に切り上げる。"""
    match = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?", duration)
    if match is None or not any(match.groups()):
        raise ValueError(f"長さの形式が合いません: {duration}")
    minutes, seconds = (int(value or 0) for value in match.groups())
    return minutes + math.ceil(seconds / 60)


def used_minutes(ledger):
    """これまでの実験の分数の合計。"""
    return sum(entry["minutes"] for entry in ledger)


def reserve(ledger, label, planned):
    """始める実験の予定の分数を足した、新しい一覧を返す。途中で中断しても、合計から漏れないようにする。"""
    return ledger + [{"label": label, "status": "started", "minutes": planned}]


def settle(ledger, status, minutes):
    """最後の実験の予定の分数を、実績に置き換えた一覧を返す。"""
    return ledger[:-1] + [{**ledger[-1], "status": status, "minutes": minutes}]


def check_budget(used, planned, limit=LIMIT_MINUTES):
    """次の実験を最後まで動かしても、上限を超えないことを確かめる。"""
    if used + planned > limit:
        raise RuntimeError(f"アクションの合計が {limit} 分を超えます（使用済み {used} 分、次の実験 {planned} 分）")
