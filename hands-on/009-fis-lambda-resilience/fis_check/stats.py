# 成功の割合と、表示の時間の集計。
import math


def percentile(values, percent):
    """実際に測った値の中から、指定した割合の位置の値を返す（nearest-rank）。"""
    if not values:
        raise ValueError("値がありません")
    ordered = sorted(values)
    # 件数が少ないので、2 つの値の間を補わない。
    return ordered[max(1, math.ceil(len(ordered) * percent / 100)) - 1]


def summarize(calls):
    """呼び出しの一覧を、件数・割合・時間にまとめる。"""
    if not calls:
        return {"count": 0}
    # スロットリングは、起こした障害とは別の原因の失敗なので、混ざっていたら集計しない。
    if any(call.throttled for call in calls):
        raise ValueError("スロットリングが起きた呼び出しが含まれています。測り直してください")
    durations = [call.duration_ms for call in calls]
    ok = sum(call.ok for call in calls)
    return {
        "count": len(calls),
        "ok": ok,
        "shown": sum(call.recommendations_shown for call in calls),
        "ok_rate": round(ok / len(calls) * 100, 1),
        "p50_ms": percentile(durations, 50),
        "p95_ms": percentile(durations, 95),
        "attempts_per_page": round(sum(len(call.results) for call in calls) / len(calls), 2),
    }
