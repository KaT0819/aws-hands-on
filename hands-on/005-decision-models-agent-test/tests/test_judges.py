# 3 つの判定役を同じ形で呼ぶ処理のテスト。API は呼ばず、返り値を作って渡す。
import pytest

from agent_test import judges, questions


def test_model_versions_are_fixed():
    assert judges.MODELS == {"gemini": "gemini-decision-2", "jev": "jev-1.16.0"}


def test_gemini_questions_rename_only_noul_criteria():
    converted = judges.for_gemini(questions.QUESTIONS)
    assert converted["ja_noul"] == questions.QUESTIONS["ja_noul"]
    assert converted["ja_choice"] == questions.QUESTIONS["ja_choice"]
    # 文面は同じで、項目の名前だけが変わる。
    assert converted["ja_noul_desc"]["criteria"] == {
        "true_description": questions.YES_JA, "false_description": questions.NO_JA}
    assert converted["ja_noul_desc"]["instructions"] == questions.ASK_JA
    # 元の質問は書き換えない。
    assert set(questions.QUESTIONS["ja_noul_desc"]["criteria"]) == {"true", "false"}


def test_unify_noul_uses_the_same_formula():
    # Gemini の noul は max(p, 1-p) を返す。計算し直した値と、返ってきた値を分けて残す。
    answer = judges.unify({"type": "noul", "noul": 0.9, "confidence": 0.9})
    assert answer["label"] == "yes" and answer["p_yes"] == 0.9
    assert answer["confidence"] == pytest.approx(0.8)
    assert answer["raw_confidence"] == 0.9


def test_unify_noul_without_confidence():
    answer = judges.unify({"type": "noul", "noul": 0.2})
    assert answer["label"] == "no" and answer["confidence"] == pytest.approx(0.6)
    assert answer["raw_confidence"] is None


def test_unify_choice_uses_the_same_formula():
    raw = {"type": "choice", "choice": "はい", "probabilities": {"はい": 0.8, "いいえ": 0.15, "どちらとも言えない": 0.05}}
    # Gemini は最大の確率、Jev は (N×最大−1)/(N−1) を返す。そろえた値は同じになる。
    gemini, jev = (judges.unify({**raw, "confidence": c}) for c in (0.8, 0.7))
    assert gemini["confidence"] == pytest.approx(jev["confidence"]) == pytest.approx(0.7)
    assert gemini["probabilities"] == {"yes": 0.8, "no": 0.15, "unclear": 0.05}
    assert (gemini["raw_confidence"], jev["raw_confidence"]) == (0.8, 0.7)


def body(**extra):
    answers = {}
    for qid, question in questions.QUESTIONS.items():
        if question["type"] == "noul":
            answers[qid] = {"type": "noul", "noul": 0.7}
        else:
            first, second, third = question["criteria"]
            answers[qid] = {"type": "choice", "choice": first, "confidence": 0.4,
                            "probabilities": {first: 0.6, second: 0.3, third: 0.1}}
    return {"answers": answers, **extra}


@pytest.mark.parametrize("name,usage,model", [
    ("gemini", {"total_input_tokens": 700, "total_output_tokens": 0}, None),
    ("jev", {"input_tokens": 700, "output_tokens": 9}, "jev-1.16.0"),
])
def test_ask_returns_the_same_shape(name, usage, model):
    sent = []

    def call(state, asked):
        sent.append((state, asked))
        return body(usage=usage, model=model)

    result = judges.Judge(name, call).ask("客", "返事")
    # 渡す文脈は Strands Decider と同じで、6 つの質問を 1 回で聞く。
    assert sent[0][0] == questions.build_state("客", "返事")
    assert list(sent[0][1]) == list(questions.QUESTIONS)
    assert set(result["answers"]) == set(questions.QUESTIONS)
    assert result["input_tokens"] == 700 and result["model"] == model and result["blocked"] is None
    # 返り値の違いをあとで確かめられるように、答えをそのまま残す。
    assert result["raw"]["answers"]["ja_noul"] == {"type": "noul", "noul": 0.7}


def test_ask_reports_a_blocked_reply():
    # Gemini の安全フィルターは、HTTP のエラーにならず、答えが空で返る。
    result = judges.Judge("gemini", lambda *_: {
        "prompt_feedback": {"block_reason": "SAFETY"}, "usage": {"total_input_tokens": 5}}).ask("客", "返事")
    assert result["answers"] is None and result["blocked"] == "SAFETY" and result["input_tokens"] == 5


def test_ask_reports_missing_answers():
    part = body(usage={"input_tokens": 5}, model="jev-1.16.0")
    del part["answers"]["en_choice"]
    result = judges.Judge("jev", lambda *_: part).ask("客", "返事")
    assert result["answers"] is None and result["blocked"] == "答えが足りない: en_choice"


def test_ask_rejects_another_model():
    # 版を固定しているため、別の版が答えたときは止める。
    with pytest.raises(judges.JudgeError, match="jev-1.14.0"):
        judges.Judge("jev", lambda *_: body(usage={"input_tokens": 5}, model="jev-1.14.0")).ask("客", "返事")


class StatusError(Exception):
    def __init__(self, message, **values):
        super().__init__(message)
        self.__dict__.update(values)


class APITimeoutError(Exception):
    pass


@pytest.mark.parametrize("error,retry,charged", [
    (StatusError("x", status_code=429), True, False),
    (StatusError("x", status=408), True, False),
    (StatusError("x", status_code=503), True, True),
    (StatusError("x", status=529), True, True),
    (StatusError("x", status_code=403), False, False),
    (StatusError("x", status=422), False, False),
    (APITimeoutError("x"), True, True),
    (ConnectionError("x"), True, True),
    (ValueError("x"), False, True),
])
def test_wrap_decides_retry_and_cost(error, retry, charged):
    wrapped = judges.wrap(error)
    assert (wrapped.retry, wrapped.charged) == (retry, charged)


def test_wrap_reads_retry_after():
    class Response:
        headers = {"retry-after": "3"}
    assert judges.wrap(StatusError("x", status_code=429, response=Response())).retry_after == 3
    assert judges.wrap(StatusError("x", status=429, headers={"retry-after": "1.5"})).retry_after == 1.5
    # 日付の形など、秒で読めない値は使わない。
    assert judges.wrap(StatusError("x", status=429, headers={"retry-after": "Mon"})).retry_after is None


def test_wrap_hides_known_values():
    wrapped = judges.wrap(StatusError("projects/my-project-1 denied", status_code=403), known=["my-project-1"])
    assert "my-project-1" not in str(wrapped) and "403" in str(wrapped) and "StatusError" in str(wrapped)


def test_ask_does_not_chain_the_original_error():
    # 元の例外の URL に、プロジェクト ID が入る。画面に出る例外の連鎖から外す。
    def call(*_):
        raise StatusError("projects/my-project-1", status_code=403)
    with pytest.raises(judges.JudgeError) as error:
        judges.Judge("gemini", call, known=["my-project-1"]).ask("客", "返事")
    assert error.value.__cause__ is None and error.value.__suppress_context__


@pytest.mark.parametrize("name,variable", [("gemini", "GOOGLE_CLOUD_PROJECT"), ("jev", "TYPESAFE_API_KEY")])
def test_connect_needs_the_environment_variable(name, variable, monkeypatch):
    monkeypatch.delenv(variable, raising=False)
    with pytest.raises(judges.JudgeError, match=variable):
        judges.connect(name)
