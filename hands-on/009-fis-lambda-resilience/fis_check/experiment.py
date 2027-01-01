# 実験 1 回の記録を、障害の前・間・あとに分けて集計する。
from fis_check.budget import action_minutes
from fis_check.calls import Call
from fis_check.stats import summarize
from fis_check.timeline import between, onset, recovery


# 障害の終わりの直前を、集計から除く秒数。再試行の途中で障害が消えた表示が混ざるのを防ぐ。
TAIL_SECONDS = 5


def action_period(experiment):
    """アクションが動いていた時間を、UNIX 時間の（開始, 終わり）で返す。始まらなかった場合は None。"""
    # このハンズオンの実験は、アクションを 1 つだけ持つ。
    [action] = experiment["actions"].values()
    if "startTime" not in action:
        return None
    return action["startTime"].timestamp(), action["endTime"].timestamp()


def by_strategy(calls: list[Call]):
    """備えごとに集計する。"""
    names = dict.fromkeys(call.strategy for call in calls)
    return {name: summarize([call for call in calls if call.strategy == name]) for name in names}


def summarize_run(calls, experiment, settle_seconds, slow_ms, percentage=100):
    """実験の前・間・あとの表示を、備えごとにまとめる。"""
    start, end = action_period(experiment)
    [action] = experiment["actions"].values()
    # 効き始めと回復は、影響がそのまま表に出る「対策なし」の表示で測る。
    unprotected = [call for call in calls if call.strategy == "none"]
    started = onset(unprotected, start, end, slow_ms) if unprotected else None
    if started and percentage < 100:
        # 一部の呼び出しだけに障害を起こす実験では、正常な表示が最後まで混ざるため、最後の正常な表示に意味がない。
        del started["last_healthy_s"]
    return {
        "status": experiment["state"]["status"],
        "minutes": action_minutes(action["startTime"], action["endTime"]),
        "action_seconds": round(end - start, 1),
        "before": by_strategy(between(calls, 0, start)),
        # 拡張が設定を読みに行く間隔のあいだは、障害が効いている表示と効いていない表示が混ざるので除く。
        "during": by_strategy(between(calls, start + settle_seconds, end - TAIL_SECONDS)),
        # 「対策なし」を呼んでいない実験では、測っていないことを None で表す。
        "onset": started,
        "recovery_s": recovery(unprotected, end, slow_ms) if unprotected else None,
    }
