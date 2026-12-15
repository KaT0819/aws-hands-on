from decimal import Decimal

from ergo_bench.metrics import (
    RunRecord,
    summarize,
    text_from_response,
    tool_uses_from_response,
    usage_from_response,
)
from ergo_bench.pricing import Price, Usage

RESPONSE = {
    "output": {
        "message": {
            "role": "assistant",
            "content": [
                {"reasoningContent": {"reasoningText": {"text": "考え中"}}},
                {"text": "答えは"},
                {"text": "42 です。"},
                {"toolUse": {"toolUseId": "t1", "name": "get_stock", "input": {"item": "apple"}}},
            ],
        }
    },
    "stopReason": "tool_use",
    "usage": {
        "inputTokens": 12,
        "outputTokens": 34,
        "totalTokens": 46,
        "cacheReadInputTokens": 5,
        "cacheWriteInputTokens": 6,
    },
}


def record(model="m1", task="qa", *, elapsed=1.0, inp=100, out=200, ok=True, met=None, **kw):
    return RunRecord(
        model_id=model,
        task_id=task,
        ok=ok,
        elapsed_seconds=elapsed,
        usage=Usage(inp, out),
        turns=kw.get("turns", 1),
        stop_reason=kw.get("stop_reason", "end_turn"),
        output_text=kw.get("output_text", "out"),
        error_code=kw.get("error_code"),
        expectation_met=met,
    )


def test_usage_from_response_reads_all_token_fields():
    assert usage_from_response(RESPONSE) == Usage(12, 34, 5, 6)


def test_usage_from_response_treats_missing_usage_as_zero():
    assert usage_from_response({}) == Usage(0, 0)


def test_text_from_response_joins_text_blocks_and_skips_reasoning():
    assert text_from_response(RESPONSE) == "答えは42 です。"


def test_text_from_response_without_message_is_empty():
    assert text_from_response({}) == ""


def test_tool_uses_from_response_returns_tool_use_blocks():
    assert tool_uses_from_response(RESPONSE) == [
        {"toolUseId": "t1", "name": "get_stock", "input": {"item": "apple"}}
    ]


def test_summarize_groups_by_model_and_task_in_first_seen_order():
    rows = summarize(
        [record("m1", "qa"), record("m2", "qa"), record("m1", "code"), record("m1", "qa")],
        {},
    )
    assert [(r.model_id, r.task_id, r.runs) for r in rows] == [
        ("m1", "qa", 2),
        ("m2", "qa", 1),
        ("m1", "code", 1),
    ]


def test_summarize_uses_median_elapsed_and_mean_tokens():
    rows = summarize(
        [
            record(elapsed=1.0, inp=100, out=10),
            record(elapsed=9.0, inp=200, out=20),
            record(elapsed=2.0, inp=300, out=30),
        ],
        {},
    )
    assert rows[0].median_elapsed_seconds == 2.0
    assert rows[0].mean_input_tokens == 200
    assert rows[0].mean_output_tokens == 20


def test_summarize_estimates_mean_cost_per_run():
    prices = {"m1": Price(Decimal("1.00"), Decimal("3.00"))}
    rows = summarize(
        [record(inp=1_000_000, out=0), record(inp=0, out=1_000_000)],
        prices,
    )
    assert rows[0].mean_cost_usd == Decimal("2.00")


def test_summarize_leaves_cost_empty_for_model_without_price():
    assert summarize([record()], {})[0].mean_cost_usd is None


def test_summarize_excludes_failed_runs_from_statistics_and_counts_them():
    rows = summarize(
        [
            record(elapsed=1.0, inp=100, out=10),
            record(elapsed=0.2, inp=0, out=0, ok=False, error_code="ThrottlingException"),
        ],
        {},
    )
    row = rows[0]
    assert row.runs == 2
    assert row.failures == 1
    assert row.median_elapsed_seconds == 1.0
    assert row.mean_input_tokens == 100
    assert row.error_codes == ("ThrottlingException",)


def test_summarize_all_failed_has_no_statistics():
    row = summarize([record(ok=False, error_code="AccessDeniedException")], {})[0]
    assert row.median_elapsed_seconds is None
    assert row.mean_input_tokens is None
    assert row.mean_output_tokens is None
    assert row.mean_cost_usd is None


def test_summarize_counts_expectation_only_for_checked_runs():
    rows = summarize([record(met=True), record(met=False), record(met=True)], {})
    assert (rows[0].expectation_met, rows[0].expectation_checked) == (2, 3)


def test_summarize_expectation_is_zero_when_task_has_no_check():
    row = summarize([record(met=None)], {})[0]
    assert (row.expectation_met, row.expectation_checked) == (0, 0)


def test_summarize_collects_distinct_stop_reasons_and_max_turns():
    rows = summarize(
        [
            record(stop_reason="end_turn", turns=2),
            record(stop_reason="max_tokens", turns=3),
            record(stop_reason="end_turn", turns=2),
        ],
        {},
    )
    assert rows[0].stop_reasons == ("end_turn", "max_tokens")
    assert rows[0].max_turns == 3


def test_summarize_empty_input_returns_no_rows():
    assert summarize([], {}) == []
