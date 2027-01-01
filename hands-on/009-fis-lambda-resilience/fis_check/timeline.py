# 障害が効き始めるまでと、消えるまでの時間を、呼び出しの記録から計算する。


def between(calls, start, end):
    """開始の時刻以降、終わりの時刻より前に呼び始めた呼び出しを返す。"""
    return [call for call in calls if start <= call.started_at < end]


def is_affected(call, slow_ms):
    """障害の影響を受けたか。ページが失敗したか、決めた時間より遅ければ、影響ありとみなす。"""
    return not call.ok or call.duration_ms >= slow_ms


def onset(calls, action_start, action_end, slow_ms):
    """アクションの開始から、最初の影響と、最後の正常な表示までの秒数を返す。"""
    during = between(calls, action_start, action_end)
    affected = [call.started_at for call in during if is_affected(call, slow_ms)]
    if not affected:
        return {"first_affected_s": None, "last_healthy_s": None}
    # 最後の影響より前の、正常な表示だけを数える（影響が消えたあとの表示を含めない）。
    healthy = [call.started_at for call in between(during, action_start, max(affected)) if not is_affected(call, slow_ms)]
    return {
        # 最初に影響が出るまで。
        "first_affected_s": round(min(affected) - action_start, 1),
        # 正常な表示が最後に見られるまで。このあとは、影響が消えるまで、すべての表示が影響を受けている。
        "last_healthy_s": round(max(healthy) - action_start, 1) if healthy else None,
    }


def recovery(calls, action_end, slow_ms):
    """アクションの終わりから、影響を受けた表示が最後に見られるまでの秒数を返す。"""
    affected = [call.started_at for call in calls if call.started_at >= action_end and is_affected(call, slow_ms)]
    return round(max(affected) - action_end, 1) if affected else 0
