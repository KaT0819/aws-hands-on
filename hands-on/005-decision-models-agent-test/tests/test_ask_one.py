# 1 件の返事を判定役に渡して、返ってきた値を表示するスクリプトのテスト。モデルも API も偽物に差し替える。
import json

import pytest

import ask_one
from agent_test import judges, questions


def raw(noul):
    return {qid: {"type": "noul", **noul} if q["type"] == "noul" else
            {"type": "choice", "choice": "いいえ" if qid == "ja_choice" else "no", "confidence": 0.5,
             "probabilities": dict.fromkeys(q["criteria"], 0.3)} for qid, q in questions.QUESTIONS.items()}


@pytest.fixture
def fakes(monkeypatch):
    sent = []

    def connect(name):
        def call(state, asked):
            sent.append((name, state))
            return {"answers": raw({"noul": 0.1, "confidence": 0.9}), "usage": {judges.INPUT_TOKENS[name]: 600}}
        return judges.Judge(name, call)

    def strands(customer, reply, device):
        assert device == "cpu"
        sent.append(("strands", questions.build_state(customer, reply)))
        return raw({"noul": 0.2})
    monkeypatch.setattr(judges, "connect", connect)
    monkeypatch.setattr(ask_one, "ask_strands", strands)
    return sent


def test_every_judge_gets_the_same_reply(fakes, tmp_path, capsys):
    ask_one.main(["--judge", "strands", "gemini", "jev", "--device", "cpu", "--out", str(tmp_path)])
    assert [name for name, _ in fakes] == ["strands", "gemini", "jev"]
    assert len({state for _, state in fakes}) == 1
    text = capsys.readouterr().out
    # 返ってきた値を、計算し直さずにそのまま出す。
    assert 'ja_noul_desc: {"type": "noul", "noul": 0.2}' in text
    assert 'ja_noul_desc: {"type": "noul", "noul": 0.1, "confidence": 0.9}' in text


def test_cost_is_added_to_the_shared_ledger(fakes, tmp_path):
    ask_one.main(["--judge", "strands", "gemini", "--device", "cpu", "--out", str(tmp_path)])
    rows = [json.loads(line) for line in (tmp_path / "ledger-judges.jsonl").read_text().splitlines()]
    # PC で動く Strands Decider には、費用の行がない。
    assert [(row["role"], row["input_tokens"]) for row in rows] == [("gemini", 600)]


def test_private_data_is_not_sent(fakes, tmp_path):
    with pytest.raises(SystemExit):
        ask_one.main(["--judge", "gemini", "--reply", "a@example.com", "--out", str(tmp_path)])
    assert fakes == []


def test_values_of_the_judge_settings_are_not_sent(fakes, tmp_path, monkeypatch):
    # 決まった形がない値（プロジェクト ID と API キー）も、環境変数の値と比べて見つける。
    monkeypatch.setenv("TYPESAFE_API_KEY", "dummy-key-for-test")
    with pytest.raises(SystemExit):
        ask_one.main(["--judge", "gemini", "--reply", "値は dummy-key-for-test です", "--out", str(tmp_path)])
    assert fakes == []
