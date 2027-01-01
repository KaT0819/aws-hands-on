"""見積もりの結果を、端末で読む表にする。AWS は呼ばない。"""

import unicodedata


def width(text):
    # 全角の文字を 2 桁と数える。
    return sum(2 if unicodedata.east_asian_width(char) in "FWA" else 1 for char in text)


def pad(text, size):
    # 全角を含む文字列を、右側の空白で同じ幅にそろえる。
    return text + " " * (size - width(text))


def _usd(cost):
    # ごく小さい費用が 0 に見えないようにする。
    return "0.0001 未満" if 0 < cost < 0.0001 else f"{cost:,.4f}"


def _source(line):
    # 1 行にまとめたリソースが複数あるときは、残りの数を添える。
    rest = len(line.sources) - 1
    return line.sources[0] + (f" ほか {rest}" if rest else "")


def render(rows, free, problems, total, limit, reasons):
    header = ("項目", "リソース", "1 か月の量", "月額（USD）")
    # 費用の高い項目から並べる。
    body = [
        (line.label, _source(line), f"{line.amount.normalize():,f} {line.unit}", _usd(cost))
        for line, cost in sorted(rows, key=lambda row: -row[1])
    ]
    sizes = [max(width(row[column]) for row in [header, *body]) for column in range(4)]
    out = []
    for number, row in enumerate([header, *body]):
        cells = [pad(cell, size) for cell, size in zip(row[:3], sizes)]
        # 月額だけは、桁をそろえるために右に寄せる。
        out.append("  ".join([*cells, " " * (sizes[3] - width(row[3])) + row[3]]))
        if number == 0:
            out.append("-" * (sum(sizes) + 6))

    out += ["", f"料金がかからないと決めたもの: {len(free)} 件"]
    out.append(f"計算できない項目: {len(problems)} 件")
    out += [f"  - {problem.name}: {problem.reason}" for problem in problems]
    out += ["", f"合計: {total:,.2f} USD／月（上限 {limit} USD）"]
    out.append("判定: 停止" if reasons else "判定: 通過")
    out += [f"  - {reason}" for reason in reasons]
    return "\n".join(out)
