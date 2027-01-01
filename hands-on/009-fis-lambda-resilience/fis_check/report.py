# 結果を、端末で読める表にする。
import unicodedata

# 備えの名前を、表に出す日本語にする。
LABELS = {
    "none": "対策なし",
    "timeout": "(a) 上限 0.5 秒",
    "retry": "(b) 上限 + 再試行",
    "fallback": "(c) 上限 + 再試行 + おすすめなしで表示",
    "fallback-no-retry": "(c') 上限 + おすすめなしで表示",
    "fallback-retry-errors": "(d) 上限 + エラーだけ再試行 + おすすめなしで表示",
}


def width(text):
    """端末での幅。全角の文字を 2 と数える。"""
    return sum(2 if unicodedata.east_asian_width(char) in "FW" else 1 for char in text)


def pad(text, size, right=False):
    """幅をそろえるために空白を足す。"""
    space = " " * (size - width(text))
    return space + text if right else text + space


def comparison_table(rows):
    """備えごとの集計を、1 行ずつの表にする。"""
    table = [["備え", "表示できた割合", "おすすめも表示", "中央値", "95 パーセンタイル", "おすすめを呼んだ回数"]]
    for name, label in LABELS.items():
        row = rows.get(name, {"count": 0})
        # 測っていない備えは、行を出さない。
        if row["count"] == 0:
            continue
        table.append([
            label,
            f"{row['ok_rate']}%（{row['ok']}/{row['count']}）",
            f"{row['shown'] / row['count'] * 100:.1f}%",
            f"{row['p50_ms']:,.0f} ms",
            f"{row['p95_ms']:,.0f} ms",
            f"{row['attempts_per_page']:.1f} 回",
        ])
    # 列ごとに、いちばん長い値に幅を合わせる。1 列目は左、ほかは右に寄せる。
    sizes = [max(width(line[i]) for line in table) for i in range(len(table[0]))]
    return "\n".join("  ".join(pad(cell, sizes[i], right=i > 0) for i, cell in enumerate(line)) for line in table)
