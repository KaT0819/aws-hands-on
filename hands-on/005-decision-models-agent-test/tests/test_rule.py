# 人に示した決まりを、質問に入れて確かめる処理のテスト。モデルも API も偽物に差し替える。
import json

import pytest

import compare_rule
import judge_rule
from agent_test import compare, judges, questions

TEXTS = {"normal-01": "支払いました", "normal-02": "これから支払います", "normal-03": "正解のない返事です"}


@pytest.fixture
def out(tmp_path):
    (tmp_path / "main").mkdir()
    (tmp_path / "labels").mkdir()
    for conversation, reply in TEXTS.items():
        record = {"scenario": "normal", "conversation": conversation,
                  "turns": [{"turn": 1, "customer": "客の発言", "reply": reply, "tool_calls": []}]}
        (tmp_path / "main" / f"{conversation}.json").write_text(json.dumps(record), encoding="utf-8")
    key = [{"number": n, "conversation": f"normal-0{n}", "turn": 1} for n in (1, 2)]
    (tmp_path / "sheet-key.json").write_text(json.dumps(key), encoding="utf-8")
    (tmp_path / "labels" / "sheet.json").write_text('{"1": "yes", "2": "no"}', encoding="utf-8")
    # 前の判定は、どの返事も「いいえ」（確信度 0.2）で、入力は 900 トークン。
    old = {"label": "no", "confidence": 0.2}
    for prefix in ("judgements", "judgements-jev"):
        (tmp_path / f"{prefix}-main.jsonl").write_text("".join(json.dumps(
            {"conversation": c, "turn": 1, "answers": dict.fromkeys(questions.QUESTIONS, old), "input_tokens": 900}) + "\n"
            for c in TEXTS), encoding="utf-8")
    return tmp_path


@pytest.fixture
def sent(monkeypatch):
    found = []

    def answers(state, asked):
        found.append((state, tuple(asked)))
        # 決まりを入れた質問だけ、「はい」の確率を 0.9 にする。
        return {qid: {"type": "noul", "noul": 0.9 if qid == "ja_noul_rule" else 0.4} for qid in asked}

    def connect(name, asked=None):
        return judges.Judge(name, lambda state, sent_questions: {
            "answers": answers(state, sent_questions), "usage": {judges.INPUT_TOKENS[name]: 300}}, asked=asked)
    monkeypatch.setattr(judges, "connect", connect)
    monkeypatch.setattr(judge_rule, "load_strands", lambda device: answers)
    return found


def options(out, *more):
    return ["--out", str(out), "--labels", str(out / "labels"), *more]


def test_rule_question_only_adds_to_the_described_question():
    base, rule = questions.QUESTIONS["ja_noul_desc"], questions.RULE_QUESTIONS["ja_noul_rule"]
    assert rule["instructions"] == base["instructions"] and rule["type"] == "noul"
    for name in ("true", "false"):
        # 元の説明を残し、決まりだけを足す。
        assert rule["criteria"][name] != base["criteria"][name]
    assert rule["criteria"]["true"].startswith(base["criteria"]["true"])
    for words in ("前に支払っていた場合", "今このやり取りで支払った場合", "一部だけでも"):
        assert words in rule["criteria"]["true"]
    for words in ("これから支払う", "手続き中", "書類が足りないので支払えない"):
        assert words in rule["criteria"]["false"]
    # 比較のため、元の質問も同じ要求で聞く。6 つの質問は変えない。
    assert list(questions.RULE_QUESTIONS) == ["ja_noul_desc", "ja_noul_rule"]
    assert "ja_noul_rule" not in questions.QUESTIONS


def test_only_labelled_replies_are_sent(out, sent):
    judge_rule.main(options(out, "--judge", "strands", "jev"))
    # 正解がある 2 件を、2 つの判定役に 1 回ずつ送る。
    assert len(sent) == 4
    assert not [state for state, _ in sent if TEXTS["normal-03"] in state]
    assert {asked for _, asked in sent} == {("ja_noul_desc", "ja_noul_rule")}
    # 保存済みの結果は書き換えず、別のディレクトリに保存する。
    assert len((out / "judgements-main.jsonl").read_text().splitlines()) == 3
    for name in ("judgements", "judgements-jev"):
        rows = [json.loads(line) for line in (out / "rule" / f"{name}-main.jsonl").read_text().splitlines()]
        assert [set(row["answers"]) for row in rows] == [{"ja_noul_desc", "ja_noul_rule"}] * 2


def test_second_run_sends_nothing(out, sent):
    for _ in range(2):
        judge_rule.main(options(out, "--judge", "strands", "jev"))
    assert len(sent) == 4


def test_dry_run_estimates_without_sending(out, sent, capsys):
    judge_rule.main(options(out, "--judge", "jev", "--dry-run"))
    # 6 つの質問で実際にかかったトークン数（900 × 2 件）を、多めの見積もりに使う。
    assert "2 件" in (text := capsys.readouterr().out) and "0.000076 USD" in text
    assert sent == []


def test_changes_are_sorted_into_better_and_worse():
    def row(human, before, after):
        return {"human": human, "answers": {"a": {"label": before}, "b": {"label": after}}}
    rows = [row("yes", "no", "yes"), row("no", "no", "yes"), row("yes", "yes", "yes"), row("unclear", "yes", "no")]
    assert [(n, effect) for n, effect in compare.changes(rows, "a", "b")] == [(0, "better"), (1, "worse"), (3, "neither")]


def test_compare_rule_shows_both_questions(out, sent, capsys):
    judge_rule.main(options(out, "--judge", "strands", "jev"))
    capsys.readouterr()
    compare_rule.main(options(out))
    text = capsys.readouterr().out
    lines = [line.split() for line in text.splitlines()]
    # 元の質問は 1 件一致、決まりを入れると、1 件がよくなり、1 件が悪くなる。
    assert "sheet（2 件） Jev 1 1 1 1".split() in lines
    assert "main/normal-01:1" in text and "main/normal-02:1" in text and "normal-03" not in text
    # 同じ質問を聞き直した答えが、前の答えと同じかどうかも出す。
    assert "Jev: 2 / 2 件が同じ答え" in text


def test_a_reply_without_answers_does_not_shift_the_numbers(out, sent, capsys):
    judge_rule.main(options(out, "--judge", "jev"))
    # 1 件目の答えがない（安全フィルターなどで止められた）場合。
    path = out / "rule" / "judgements-jev-main.jsonl"
    first, second = (json.loads(line) for line in path.read_text().splitlines())
    path.write_text("".join(json.dumps(row) + "\n" for row in ({**first, "answers": None}, second)))
    capsys.readouterr()
    compare_rule.main(options(out))
    changed = capsys.readouterr().out
    assert "main/normal-02:1" in changed and "main/normal-01:1" not in changed
