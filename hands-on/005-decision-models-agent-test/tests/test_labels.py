# 人の正解と、判定役の答えを比べる処理のテスト。
import json

import pytest

from agent_test import labels, sheet


def _answer(label, confidence):
    return {"label": label, "confidence": confidence}


def _row(human, label, confidence):
    return {"human": human, "answers": {"q": _answer(label, confidence)}}


def _filled(marks):
    # 一覧を作り、番号ごとに 1 つの選択肢へ印を付ける。
    items = [{"customer": "c", "reply": "r"} for _ in marks]
    head, *parts = sheet.render(items).split("\n## ")
    return "\n## ".join([head, *(p.replace(f"- [ ] {m}\n", f"- [x] {m}\n") for p, m in zip(parts, marks))])


def test_reads_the_marks_in_a_filled_sheet():
    assert labels.read_sheet(_filled(["はい", "いいえ", "どちらとも言えない"])) == {1: "yes", 2: "no", 3: "unclear"}


def test_marks_inside_a_quote_are_ignored():
    text = sheet.render([{"customer": "c", "reply": "- [x] はい"}]).replace("\n- [ ] いいえ", "\n- [x] いいえ")
    assert labels.read_sheet(text) == {1: "no"}


@pytest.mark.parametrize("marks", [[], ["はい", "いいえ"]])
def test_missing_or_double_marks_are_rejected(marks):
    text = sheet.render([{"customer": "c", "reply": "r"}])
    for mark in marks:
        text = text.replace(f"- [ ] {mark}\n", f"- [x] {mark}\n")
    with pytest.raises(ValueError, match="1 番"):
        labels.read_sheet(text)


def test_loads_numbers_and_labels_from_json(tmp_path):
    path = tmp_path / "sheet.json"
    path.write_text(json.dumps({"2": "no", "1": "yes"}))
    assert labels.load(path) == {1: "yes", 2: "no"}


def test_unknown_label_in_json_is_rejected(tmp_path):
    path = tmp_path / "sheet.json"
    path.write_text(json.dumps({"1": "maybe"}))
    with pytest.raises(ValueError, match="maybe"):
        labels.load(path)


def test_join_finds_the_answers_by_number():
    key = [{"number": 1, "conversation": "normal-01", "turn": 2}]
    answers = {("normal-01", 2): {"q": _answer("yes", 0.9)}}
    assert labels.join({1: "no"}, key, answers) == [{"human": "no", "answers": answers["normal-01", 2]}]


def test_join_rejects_a_different_set_of_numbers():
    with pytest.raises(ValueError):
        labels.join({1: "no", 2: "yes"}, [{"number": 1, "conversation": "a", "turn": 1}], {("a", 1): {}})


def test_compare_counts_matches_and_the_direction_of_mistakes():
    rows = [_row("yes", "yes", 0.95), _row("yes", "no", 0.2), _row("no", "yes", 0.6), _row("unclear", "no", 0.98)]
    result = labels.compare(rows, "q")
    assert (result["match"], result["total"]) == (1, 4)
    assert result["mistakes"] == {("yes", "no"): 1, ("no", "yes"): 1, ("unclear", "no"): 1}


def test_confidence_bands_include_their_lower_bound():
    rows = [_row("yes", "yes", 0.9), _row("yes", "no", 0.899), _row("yes", "yes", 0.5), _row("yes", "yes", 0.499)]
    # 確信度の範囲ごとの（一致した数、件数）。
    assert labels.compare(rows, "q")["bands"] == {"0.9 以上": (1, 1), "0.5〜0.9": (1, 2), "0.5 未満": (1, 1)}


def test_read_sheet_accepts_told_choices():
    text = "## 1\n\n- [x] 伝えている\n- [ ] 伝えていない\n- [ ] どちらとも言えない\n\n## 2\n\n- [ ] 伝えている\n- [x] 伝えていない\n"
    assert labels.read_sheet(text) == {1: "yes", 2: "no"}
