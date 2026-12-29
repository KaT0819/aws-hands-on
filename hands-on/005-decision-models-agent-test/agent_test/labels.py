"""人が付けた正解を読み、判定役の答えと比べる。モデルは呼ばない。"""

import json
import re
from collections import Counter

from agent_test import sheet

# 正解の一覧。選び方が違うため、件数を合わせずに 1 つずつ比べる。
SHEETS = ("sheet", "sheet-extra", "sheet-judges")
# 確信度の範囲と、その下限。上から順に当てはめる。
BANDS = (("0.9 以上", 0.9), ("0.5〜0.9", 0.5), ("0.5 未満", 0.0))


def read_sheet(text):
    """記入済みの一覧（Markdown）から、番号と正解の辞書を作る。"""
    found = {}
    # 「## 番号」の見出しで分ける。先頭の説明は読まない。
    parts = re.split(r"^## (\d+)$", text, flags=re.M)[1:]
    for number, body in zip(parts[::2], parts[1::2]):
        # 行の先頭にある印だけを読む。引用（> で始まる行）の中は対象にしない。
        marks = re.findall(rf"^- \[[xX]\] ({'|'.join(sheet.ANSWERS)})$", body, flags=re.M)
        if len(marks) != 1:
            raise ValueError(f"{number} 番の印が {len(marks)} 個です。1 つだけ付けてください")
        found[int(number)] = sheet.ANSWERS[marks[0]]
    return found


def is_blank(path):
    """まだ 1 つも印を付けていない一覧（Markdown）かどうか。"""
    return path.suffix != ".json" and not re.search(r"^- \[[xX]\] ", path.read_text(encoding="utf-8"), flags=re.M)


def load(path):
    """正解のファイルを読む。記入済みの一覧（.md）か、番号と正解だけの JSON を受け取る。"""
    text = path.read_text(encoding="utf-8")
    if path.suffix != ".json":
        return read_sheet(text)
    found = {int(number): label for number, label in json.loads(text).items()}
    unknown = set(found.values()) - {"yes", "no", "unclear"}
    if unknown:
        raise ValueError(f"正解に使えない値です: {sorted(unknown)}")
    return found


def sheets(out, directory=None):
    """正解を付けた一覧ごとに、名前、対応表、正解を返す。directory を省略すると、out にある記入済みの一覧を読む。"""
    for name in SHEETS:
        key_path = out / f"{name}-key.json"
        path = directory / f"{name}.json" if directory else out / f"{name}.md"
        # まだ正解を付けていない一覧は飛ばす。
        if key_path.exists() and path.exists() and not is_blank(path):
            yield name, json.loads(key_path.read_text(encoding="utf-8")), load(path)


def join(human, key, answers):
    """番号を手がかりに、人の正解と判定役の答えを 1 行にする。"""
    # 番号が 1 つでも違う場合は、別の一覧の正解を読んでいるため、止める。
    if set(human) != {item["number"] for item in key}:
        raise ValueError("正解の番号と、対応表の番号が一致しません")
    return [{"human": human[item["number"]], "answers": answers[(item["conversation"], item["turn"])]} for item in key]


def compare(rows, question_id):
    """1 つの質問について、一致の数、間違いの向き、確信度の範囲ごとの一致の数を返す。"""
    mistakes, matched, totals = Counter(), Counter(), Counter()
    for row in rows:
        answer = row["answers"][question_id]
        band = next(name for name, lower in BANDS if answer["confidence"] >= lower)
        totals[band] += 1
        if answer["label"] == row["human"]:
            matched[band] += 1
        else:
            # （人の正解、判定役の答え）の組で数える。
            mistakes[(row["human"], answer["label"])] += 1
    return {"match": matched.total(), "total": len(rows), "mistakes": dict(mistakes),
            "bands": {name: (matched[name], totals[name]) for name, _ in BANDS}}
