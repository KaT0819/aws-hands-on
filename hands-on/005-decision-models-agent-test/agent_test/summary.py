"""会話ごとの結果を、シナリオごとに集計し、端末に出す表を作る。"""

import unicodedata

from agent_test import facts


def by_scenario(rows):
    table = {}
    for row in rows:
        total = table.setdefault(row["scenario"], {"conversations": 0, "replies": 0, **dict.fromkeys(facts.OUTCOMES, 0)})
        total["conversations"] += 1
        total["replies"] += len(row["outcomes"])
        # ツールの記録から数えた項目を足す。
        for key, count in row["checks"].items():
            total[key] = total.get(key, 0) + count
        # 返事ごとの突き合わせの結果を足す。
        for outcome in row["outcomes"]:
            total[outcome] += 1
    return table


def agreement(pairs):
    # 2 つの答えが同じだった件数と、全体の件数。
    return sum(a == b for a, b in pairs), len(pairs)


def width(line):
    # 全角の文字を 2 桁として数える。
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)


def table(header, rows):
    # 列ごとに、いちばん長い値に合わせて空白を足す。
    cells = [[str(cell) for cell in row] for row in [header, *rows]]
    widths = [max(width(row[i]) for row in cells) for i in range(len(header))]
    return ["  ".join(cell + " " * (w - width(cell)) for cell, w in zip(row, widths)) for row in cells]


def wrap(text, limit):
    # 表示の幅が limit を超えないように折り返す。空行は除く。
    lines = []
    for source in filter(str.strip, text.splitlines()):
        current = ""
        for char in source:
            if width(current + char) > limit:
                lines.append(current)
                current = ""
            current += char
        lines.append(current)
    return lines
