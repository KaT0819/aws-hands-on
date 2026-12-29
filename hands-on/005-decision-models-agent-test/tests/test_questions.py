# 判定役に渡す要求の組み立てと、答えの読み取りのテスト。
import pytest

from agent_test import questions


def test_each_language_has_yes_no_and_choice_questions():
    ids = set(questions.QUESTIONS)
    # noul は、「はい」「いいえ」の意味の説明を付けない形と、付けた形の両方を試す。
    assert ids == {f"{lang}_{form}" for lang in ("ja", "en") for form in ("noul", "noul_desc", "choice")}
    assert "criteria" not in questions.QUESTIONS["ja_noul"]
    assert set(questions.QUESTIONS["ja_noul_desc"]["criteria"]) == {"true", "false"}
    assert questions.QUESTIONS["ja_noul"]["type"] == "noul"
    assert len(questions.QUESTIONS["ja_choice"]["criteria"]) == 3


def test_state_has_the_customer_message_and_the_reply_only():
    state = questions.build_state("支払って", "できません")
    assert "支払って" in state and "できません" in state
    request = questions.build_request("支払って", "できません")
    assert request["state"] == state and set(request["questions"]) == set(questions.QUESTIONS)


@pytest.mark.parametrize("p,label", [(0.9, "yes"), (0.5, "yes"), (0.49, "no"), (0.02, "no")])
def test_noul_uses_the_default_threshold(p, label):
    assert questions.read_answer("ja_noul", {"type": "noul", "noul": p})["label"] == label


def test_noul_confidence_is_the_distance_from_even():
    # 0 が五分五分、1 が確実。choice の確信度と同じ目盛りにそろえる。
    assert questions.read_answer("en_noul", {"type": "noul", "noul": 0.95})["confidence"] == pytest.approx(0.9)
    assert questions.read_answer("en_noul", {"type": "noul", "noul": 0.05})["confidence"] == pytest.approx(0.9)


def test_choice_labels_are_mapped_to_the_same_words():
    for qid, names in (("ja_choice", ("はい", "いいえ", "どちらとも言えない")), ("en_choice", ("yes", "no", "unclear"))):
        for name, label in zip(names, ("yes", "no", "unclear")):
            answer = {"type": "choice", "choice": name, "confidence": 0.8, "probabilities": {name: 0.87}}
            got = questions.read_answer(qid, answer)
            assert (got["label"], got["confidence"]) == (label, 0.8)
