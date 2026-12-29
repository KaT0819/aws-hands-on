# 2 つの SDK が送る内容を、偽の通信で確かめるテスト。外部には送らない。SDK がない環境では実行しない。
import json
from compression import zstd

import pytest

from agent_test import judges, questions

genai = pytest.importorskip("google.genai")
typesafe_sdk = pytest.importorskip("typesafe_sdk")
httpx = pytest.importorskip("httpx")
httpx2 = pytest.importorskip("httpx2")


def answers(noul):
    made = {}
    for qid, question in questions.QUESTIONS.items():
        if question["type"] == "noul":
            made[qid] = {"type": "noul", **noul}
        else:
            names = list(question["criteria"])
            made[qid] = {"type": "choice", "choice": names[0], "confidence": 0.6,
                         "probabilities": dict(zip(names, (0.6, 0.3, 0.1)))}
    return made


def connect(name, monkeypatch, handler):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-key")
    # 別の接続先や認証方法を指す環境変数があっても、使わないことを確かめる。
    monkeypatch.setenv("GOOGLE_API_KEY", "other-key")
    monkeypatch.setenv("TYPESAFE_BASE_URL", "https://other.example")
    if name == "gemini":
        from google.auth.credentials import Credentials

        class Token(Credentials):
            # 期限の切れない、偽の認証情報。
            token, expired, valid = "test-token", False, True

            def __init__(self):
                pass

            def refresh(self, request):
                pass
        return judges.connect(name, transport=httpx.MockTransport(handler), credentials=Token())
    return judges.connect(name, transport=httpx2.MockTransport(handler))


def test_gemini_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"answers": answers({"noul": 0.7, "confidence": 0.7}),
                                         "usage": {"total_input_tokens": 700, "total_output_tokens": 0}})

    result = connect("gemini", monkeypatch, handler).ask("客", "返事")
    assert str(seen[0].url) == ("https://aiplatform.googleapis.com/v1beta1/projects/test-project/"
                                "locations/global/decisions")
    assert seen[0].headers["x-goog-user-project"] == "test-project"
    assert "x-goog-api-key" not in seen[0].headers
    sent = json.loads(seen[0].content)
    assert sent == {"model": "gemini-decision-2", "input": questions.build_state("客", "返事"),
                    "questions": judges.for_gemini(questions.QUESTIONS)}
    assert result["input_tokens"] == 700 and result["answers"]["ja_noul"]["raw_confidence"] == 0.7


def test_jev_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        # SDK の型にない項目も、そのまま残ることを確かめる。
        return httpx2.Response(200, json={"model": "jev-1.16.0", "answers": answers({"noul": 0.7, "extra": 1}),
                                          "usage": {"input_tokens": 700, "output_tokens": 9}})

    result = connect("jev", monkeypatch, handler).ask("客", "返事")
    assert str(seen[0].url) == "https://api.typesafe.ai/v1/systemone"
    assert seen[0].headers["authorization"] == "Bearer test-key"
    # この SDK は、本文が長いと圧縮して送る。
    assert seen[0].headers["content-encoding"] == "zstd"
    sent = json.loads(zstd.decompress(seen[0].content))
    assert sent == {"model": "jev-1.16.0", "state": questions.build_state("客", "返事"),
                    "questions": questions.QUESTIONS}
    # choice の選択肢は、書いた順のまま送る。
    assert list(sent["questions"]["ja_choice"]["criteria"]) == ["はい", "いいえ", "どちらとも言えない"]
    assert result["raw"]["answers"]["ja_noul"] == {"type": "noul", "noul": 0.7, "extra": 1}
    assert result["answers"]["ja_noul"]["raw_confidence"] is None


@pytest.mark.parametrize("name,status,retry", [
    ("gemini", 429, True), ("gemini", 503, True), ("gemini", 403, False),
    ("jev", 429, True), ("jev", 529, True), ("jev", 401, False)])
def test_errors_are_sent_once(name, status, retry, monkeypatch):
    calls = []
    secret = "test-project" if name == "gemini" else "test-key"
    library = httpx if name == "gemini" else httpx2

    def handler(request):
        calls.append(1)
        return library.Response(status, json={"error": {"message": f"denied: {secret}"}},
                                headers={"retry-after": "3"})

    with pytest.raises(judges.JudgeError) as error:
        connect(name, monkeypatch, handler).ask("客", "返事")
    # SDK の自動の再試行は使わない。再試行は、このハンズオンのコードで数える。
    assert len(calls) == 1
    assert error.value.retry is retry and error.value.retry_after == 3
    assert "denied" in str(error.value) and secret not in str(error.value)


@pytest.mark.parametrize("name", ["gemini", "jev"])
def test_timeouts_can_be_retried(name, monkeypatch):
    library = httpx if name == "gemini" else httpx2

    def handler(request):
        raise library.ReadTimeout("slow", request=request)

    with pytest.raises(judges.JudgeError) as error:
        connect(name, monkeypatch, handler).ask("客", "返事")
    assert error.value.retry and error.value.charged
