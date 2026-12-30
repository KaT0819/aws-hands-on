# 測定の集計。
import math
import statistics
import unicodedata


def percentile(values, percent):
    # 小さい順に並べ、percent % の位置にある実測値を返す（最近接順位法）。
    if not values:
        raise ValueError("値がありません")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percent / 100) - 1)]


def summarize(values):
    return {
        "count": len(values),
        "median": statistics.median(values),
        "p95": percentile(values, 95),
        "min": min(values),
        "max": max(values),
    }


def pad(text, width, right=False):
    # 全角の文字を 2 文字分として数え、端末で列がそろうように空白を足す。
    size = sum(2 if unicodedata.east_asian_width(c) in "FWA" else 1 for c in text)
    space = " " * max(0, width - size)
    return space + text if right else text + space
