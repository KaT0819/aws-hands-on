from ergo_bench.pricing import Usage
from ergo_bench.runner import run_task
from ergo_bench.tasks import TASKS

QA, CODEGEN, TOOL = TASKS


class FakeClient:
    """Converse の応答を順番に返す。AWS を呼ばない。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def converse(self, **kwargs):
        # messages は呼び出し側で追記されるため、その時点の内容を複製して保持する
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClock:
    def __init__(self, step):
        self.now = 0.0
        self.step = step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


def text_response(text, inp=10, out=20, stop="end_turn"):
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": stop,
        "usage": {"inputTokens": inp, "outputTokens": out},
    }


def tool_response(*calls, inp=10, out=20):
    content = [
        {"toolUse": {"toolUseId": f"id-{i}", "name": name, "input": args}}
        for i, (name, args) in enumerate(calls)
    ]
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": inp, "outputTokens": out},
    }


def test_run_task_single_turn_records_output_usage_and_time():
    client = FakeClient([text_response("こんにちは", inp=7, out=9)])
    record = run_task(client, "m1", QA, max_tokens=8192, clock=FakeClock(0.5))
    assert record.ok is True
    assert record.output_text == "こんにちは"
    assert record.usage == Usage(7, 9)
    assert record.elapsed_seconds == 0.5
    assert record.turns == 1
    assert record.stop_reason == "end_turn"
    assert record.error_code is None


def test_run_task_sends_model_prompt_and_max_tokens():
    client = FakeClient([text_response("ok")])
    run_task(client, "m1", QA, max_tokens=8192)
    call = client.calls[0]
    assert call["modelId"] == "m1"
    assert call["inferenceConfig"] == {"maxTokens": 8192}
    assert call["messages"] == [{"role": "user", "content": [{"text": QA.prompt}]}]
    assert "toolConfig" not in call


def test_run_task_sends_tool_config_only_for_tool_task():
    client = FakeClient([text_response("760 円、不足")])
    run_task(client, "m1", TOOL, max_tokens=8192)
    assert client.calls[0]["toolConfig"] == {"tools": list(TOOL.tools)}


def test_run_task_executes_tools_and_returns_results_to_model():
    client = FakeClient(
        [
            tool_response(("get_unit_price", {"item": "apple"}), ("get_stock", {"item": "orange"})),
            text_response("合計は 760 円です。みかんは在庫が不足しています。"),
        ]
    )
    record = run_task(client, "m1", TOOL, max_tokens=8192, clock=FakeClock(1.0))
    second_call_messages = client.calls[1]["messages"]
    assert second_call_messages[1]["role"] == "assistant"
    assert second_call_messages[2] == {
        "role": "user",
        "content": [
            {
                "toolResult": {
                    "toolUseId": "id-0",
                    "content": [{"json": {"item": "apple", "unit_price_jpy": 120}}],
                }
            },
            {
                "toolResult": {
                    "toolUseId": "id-1",
                    "content": [{"json": {"item": "orange", "stock": 4}}],
                }
            },
        ],
    }
    assert record.turns == 2
    assert record.usage == Usage(20, 40)
    assert record.elapsed_seconds == 2.0
    assert record.expectation_met is True


def test_run_task_marks_expectation_false_when_answer_lacks_expected_value():
    client = FakeClient([text_response("わかりません")])
    assert run_task(client, "m1", TOOL, max_tokens=8192).expectation_met is False


def test_run_task_stops_at_max_turns_and_reports_failure():
    client = FakeClient([tool_response(("get_stock", {"item": "apple"}))] * 3)
    record = run_task(client, "m1", TOOL, max_tokens=8192, max_turns=3)
    assert record.ok is False
    assert record.error_code == "MaxTurnsExceeded"
    assert record.turns == 3
    assert len(client.calls) == 3


def test_run_task_records_aws_error_code_without_message():
    class ClientError(Exception):
        def __init__(self):
            super().__init__("User: arn:aws:iam::" + "9" * 12 + ":user/x is not authorized")
            self.response = {"Error": {"Code": "AccessDeniedException", "Message": str(self)}}

    client = FakeClient([ClientError()])
    record = run_task(client, "m1", QA, max_tokens=8192)
    assert record.ok is False
    assert record.error_code == "AccessDeniedException"
    assert "arn:aws" not in record.output_text
    assert "9" * 12 in record.error_message


def test_run_task_records_exception_class_for_non_aws_error():
    client = FakeClient([TimeoutError("timed out")])
    record = run_task(client, "m1", QA, max_tokens=8192)
    assert record.error_code == "TimeoutError"


def test_run_task_keeps_usage_of_turns_completed_before_error():
    client = FakeClient(
        [tool_response(("get_stock", {"item": "apple"}), inp=11, out=22), TimeoutError()]
    )
    record = run_task(client, "m1", TOOL, max_tokens=8192)
    assert record.ok is False
    assert record.usage == Usage(11, 22)
    assert record.turns == 1


def test_run_task_includes_time_spent_in_failed_call():
    class SlowFailingClient:
        def __init__(self, clock):
            self.clock = clock

        def converse(self, **kwargs):
            self.clock.now += 10.0
            raise TimeoutError("timed out")

    clock = FakeClock(0.0)
    record = run_task(SlowFailingClient(clock), "m1", QA, max_tokens=8192, clock=clock)
    assert record.ok is False
    assert record.elapsed_seconds == 10.0
    assert record.turns == 0
