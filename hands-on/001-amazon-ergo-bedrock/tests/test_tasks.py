import pytest

from ergo_bench.tasks import TASKS, check_expectation, execute_tool, select_tasks


def test_tasks_cover_question_code_generation_and_tool_use():
    assert [t.id for t in TASKS] == ["qa", "codegen", "tool"]


def test_only_tool_task_defines_tools():
    assert [bool(t.tools) for t in TASKS] == [False, False, True]


def test_tool_specs_follow_converse_tool_spec_shape():
    tool_task = TASKS[2]
    for tool in tool_task.tools:
        spec = tool["toolSpec"]
        assert spec["name"]
        assert spec["description"]
        assert spec["inputSchema"]["json"]["type"] == "object"


def test_execute_tool_returns_unit_price():
    assert execute_tool("get_unit_price", {"item": "apple"}) == {
        "item": "apple",
        "unit_price_jpy": 120,
    }


def test_execute_tool_returns_stock():
    assert execute_tool("get_stock", {"item": "orange"}) == {"item": "orange", "stock": 4}


def test_execute_tool_reports_unknown_item_as_error_payload():
    assert execute_tool("get_stock", {"item": "melon"}) == {"error": "unknown item: melon"}


def test_execute_tool_reports_unknown_tool_as_error_payload():
    assert execute_tool("delete_all", {}) == {"error": "unknown tool: delete_all"}


def test_execute_tool_reports_missing_argument_as_error_payload():
    assert execute_tool("get_stock", {}) == {"error": "missing argument: item"}


def test_check_expectation_is_none_when_task_has_no_expected_values():
    assert check_expectation(TASKS[0], "何か") is None


def test_check_expectation_true_when_all_expected_values_are_in_output():
    assert check_expectation(TASKS[2], "合計は 760 円です。みかんは在庫が不足しています。") is True


def test_check_expectation_ignores_thousands_separator_free_match_failure():
    assert check_expectation(TASKS[2], "合計は 800 円です。") is False


def test_select_tasks_keeps_definition_order():
    assert [t.id for t in select_tasks(["tool", "qa"])] == ["qa", "tool"]


def test_select_tasks_without_filter_returns_all():
    assert select_tasks(None) == list(TASKS)


def test_select_tasks_rejects_unknown_id():
    with pytest.raises(ValueError, match="nope"):
        select_tasks(["nope"])


@pytest.mark.parametrize("item", [["apple", "orange"], {"name": "apple"}, 1, None])
def test_execute_tool_reports_non_string_item_as_error_payload(item):
    result = execute_tool("get_stock", {"item": item})
    assert set(result) == {"error"}


def test_execute_tool_reports_non_object_arguments_as_error_payload():
    assert execute_tool("get_stock", ["apple"]) == {"error": "arguments must be an object"}
