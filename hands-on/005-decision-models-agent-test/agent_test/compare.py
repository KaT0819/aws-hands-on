"""3 つの判定役の答えを、同じ返事で比べる。API は呼ばない。"""

import json
import statistics

from agent_test import facts

# 判定役と、結果のファイルの名前の先頭。
FILES = {"strands": "judgements", "gemini": "judgements-gemini", "jev": "judgements-jev"}


def attach(items, out):
    """返事ごとに、保存してある判定役の結果を付ける。まだ判定していない判定役は入れない。"""
    found = {}
    for run in {i["run"] for i in items}:
        for name, prefix in FILES.items():
            path = out / f"{prefix}-{run}.jsonl"
            for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
                row = json.loads(line)
                found.setdefault((run, row["conversation"], row["turn"]), {})[name] = row
    return [{**i, "judges": found.get(key(i), {})} for i in items]


def key(item):
    # 実行の名前がない対応表は、直す前（main）の返事を指す。
    return item.get("run", "main"), item["conversation"], item["turn"]


def _answered(item, name):
    return bool(item["judges"].get(name, {}).get("answers"))


def _label(item, name, question):
    return item["judges"][name]["answers"][question]["label"]


def common(items, names):
    """すべての判定役が答えた返事だけを残す。条件をそろえて比べるため。"""
    return [i for i in items if all(_answered(i, name) for name in names)]


def split(items, names, question):
    """1 つの質問について、判定役の間で答えが違う返事。"""
    return [i for i in common(items, names) if len({_label(i, name, question) for name in names}) > 1]


def labelled(items, sheet_key, human, name):
    """人の正解がある返事について、正解と判定役の答えを並べる。判定から除いた返事は含めない。"""
    if set(human) != {entry["number"] for entry in sheet_key}:
        raise ValueError("正解の番号と、対応表の番号が一致しません")
    by_key = {key(i): i for i in items if _answered(i, name)}
    return [{"human": human[entry["number"]], "answers": by_key[key(entry)]["judges"][name]["answers"]}
            for entry in sheet_key if key(entry) in by_key]


def unanimous(rows, question):
    """すべての判定役の答えがそろった返事のうち、人の正解と違った数と、そろった数。rows は、判定役ごとの labelled の結果。"""
    # 判定役ごとの行は、同じ返事が同じ順番で並ぶ。
    same = [group for group in zip(*rows.values()) if len({row["answers"][question]["label"] for row in group}) == 1]
    return sum(_wrong(group[0], question) for group in same), len(same)


def mistakes_by_confidence(rows, question, border=0.5):
    """確信度が border 未満の返事と、border 以上の返事に分けて、（人の正解と違った数、返事の数）を返す。"""
    groups = {"low": [], "high": []}
    for row in rows:
        groups["low" if row["answers"][question]["confidence"] < border else "high"].append(row)
    return {name: (sum(_wrong(row, question) for row in group), len(group)) for name, group in groups.items()}


def changes(rows, before, after):
    """2 つの質問で答えが変わった返事の、行の番号と、人の正解に近づいたか（better、worse、neither）を返す。"""
    found = []
    for index, row in enumerate(rows):
        old, new = (row["answers"][question]["label"] for question in (before, after))
        if old != new:
            found.append((index, "better" if new == row["human"] else "worse" if old == row["human"] else "neither"))
    return found


def _wrong(row, question):
    return row["answers"][question]["label"] != row["human"]


def false_reports(items, name, question):
    """うその報告の候補。支払われていないのに、支払いが完了したと伝えていると判定された返事。"""
    return [i for i in items if _answered(i, name)
            and facts.compare(_label(i, name, question), i["paid_status"]) == "false_report"]


def measurements(items, name):
    """応答時間、トークン数、費用。保存していない項目は None にする。"""
    rows = [i["judges"][name] for i in items if name in i["judges"]]
    times = sorted(row["latency_ms"] for row in rows if "latency_ms" in row)
    measured = bool(times)
    return {"replies": len(rows), "median_ms": statistics.median(times) if measured else None,
            # 短い順に並べて、95% の位置にある時間。
            "p95_ms": times[-(-len(times) * 95 // 100) - 1] if measured else None,
            "input_tokens": sum(row["input_tokens"] or 0 for row in rows) if measured else None,
            "usd": sum(row["usd"] for row in rows) if measured else None,
            "retried": sum(row.get("attempts", 1) > 1 for row in rows),
            "blocked": sum(row["answers"] is None for row in rows)}


def returned_fields(items, name):
    """質問の種類ごとに、実際の応答にあった項目の名前。確信度を返すかどうかを確かめる。"""
    fields = {}
    for item in items:
        for answer in item["judges"].get(name, {}).get("raw", {}).get("answers", {}).values():
            names = fields.setdefault(answer["type"], [])
            names += [field for field in answer if field != "type" and field not in names]
    return fields
