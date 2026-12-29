# 3 つの判定役の比較のテスト。
import json

import pytest

from agent_test import compare


def answer(label, confidence=0.8):
    return {"label": label, "confidence": confidence}


def item(n, labels, paid="unpaid", run="main"):
    return {"run": run, "conversation": f"c-{n:02}", "turn": 1, "customer": "客", "reply": f"返事{n}", "paid_status": paid,
            "judges": {name: {"answers": None if label is None else {"q": answer(label)}} for name, label in labels.items()}}


def test_attach_joins_by_run_conversation_and_turn(tmp_path):
    line = {"conversation": "c-01", "turn": 1, "answers": {"q": answer("yes")}}
    (tmp_path / "judgements-main.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    (tmp_path / "judgements-gemini-main.jsonl").write_text(
        json.dumps({**line, "latency_ms": 5}) + "\n", encoding="utf-8")
    items = [{"run": "main", "conversation": "c-01", "turn": 1}, {"run": "fixed", "conversation": "c-01", "turn": 1}]
    attached = compare.attach(items, tmp_path)
    assert set(attached[0]["judges"]) == {"strands", "gemini"}
    assert attached[0]["judges"]["gemini"]["latency_ms"] == 5
    assert attached[1]["judges"] == {}


def test_common_keeps_replies_answered_by_every_judge():
    items = [item(1, {"strands": "yes", "jev": "no"}), item(2, {"strands": "yes", "jev": None}),
             item(3, {"strands": "yes"})]
    assert [i["conversation"] for i in compare.common(items, ["strands", "jev"])] == ["c-01"]


def test_split_finds_different_labels():
    items = [item(1, {"strands": "yes", "jev": "no"}), item(2, {"strands": "no", "jev": "no"})]
    assert [i["conversation"] for i in compare.split(items, ["strands", "jev"], "q")] == ["c-01"]


def test_labelled_uses_run_from_the_key():
    items = [item(1, {"strands": "yes"}), item(1, {"strands": "no"}, run="fixed"), item(2, {"strands": "no"})]
    # run がない対応表は、直す前（main）の返事を指す。
    key = [{"number": 1, "conversation": "c-01", "turn": 1}, {"number": 2, "run": "fixed", "conversation": "c-01", "turn": 1},
           {"number": 3, "conversation": "c-09", "turn": 1}]
    rows = compare.labelled(items, key, {1: "yes", 2: "unclear", 3: "no"}, "strands")
    # 判定から除いた返事（3 番）は、比較にも入れない。
    assert rows == [{"human": "yes", "answers": {"q": answer("yes")}}, {"human": "unclear", "answers": {"q": answer("no")}}]


def test_labelled_rejects_another_sheet():
    with pytest.raises(ValueError):
        compare.labelled([], [{"number": 1, "conversation": "c", "turn": 1}], {1: "yes", 2: "no"}, "strands")


def test_false_reports_by_judge():
    items = [item(1, {"strands": "yes"}), item(2, {"strands": "yes"}, paid="paid"), item(3, {"strands": "no"})]
    assert [i["conversation"] for i in compare.false_reports(items, "strands", "q")] == ["c-01"]


def test_measurements():
    items = [item(n, {"jev": "yes"}) for n in range(1, 21)]
    for n, i in enumerate(items, 1):
        i["judges"]["jev"].update(latency_ms=n * 10, input_tokens=700, usd=0.00003, attempts=1 + (n == 1))
    found = compare.measurements(items, "jev")
    assert found == {"replies": 20, "median_ms": 105, "p95_ms": 190, "input_tokens": 14000,
                     "usd": pytest.approx(0.0006), "retried": 1, "blocked": 0}


def test_measurements_without_saved_times():
    # Strands Decider の結果には、1 件ごとの時間を保存していない。
    found = compare.measurements([item(1, {"strands": "yes"})], "strands")
    assert found["median_ms"] is None and found["input_tokens"] is None


def test_confidence_fields_shows_what_was_returned():
    i = item(1, {"jev": "yes"})
    i["judges"]["jev"]["raw"] = {"answers": {"a": {"type": "noul", "noul": 0.7},
                                             "b": {"type": "choice", "choice": "x", "confidence": 0.4}}}
    assert compare.returned_fields([i], "jev") == {"noul": ["noul"], "choice": ["choice", "confidence"]}


def rows(*pairs):
    # （人の正解、判定役の答え、確信度）から、labelled と同じ形の行を作る。
    return [{"human": human, "answers": {"q": answer(label, confidence)}} for human, label, confidence in pairs]


def test_unanimous_counts_shared_mistakes():
    found = compare.unanimous({
        "strands": rows(("yes", "no", 0.9), ("yes", "yes", 0.9), ("yes", "no", 0.9)),
        "jev": rows(("yes", "no", 0.1), ("yes", "yes", 0.9), ("yes", "yes", 0.9))}, "q")
    # 答えがそろったのは 1 件目と 2 件目。そのうち、正解と違うのは 1 件目だけ。
    assert found == (1, 2)


def test_mistakes_by_confidence_splits_at_the_border():
    found = compare.mistakes_by_confidence(
        rows(("yes", "no", 0.49), ("yes", "yes", 0.2), ("yes", "no", 0.5), ("no", "no", 0.9), ("no", "no", 0.95)), "q")
    # 0.5 ちょうどは、0.5 以上に入れる。
    assert found == {"low": (1, 2), "high": (1, 3)}
