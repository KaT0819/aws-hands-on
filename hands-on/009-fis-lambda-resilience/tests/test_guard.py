# 実験を始める前の検査のテスト。
import copy

from fis_check.guard import template_problems

FUNCTION = "arn:aws:lambda:us-west-2:123456789012:function:hands-on-009-recommend"
TEMPLATE = {
    "targets": {"recommend": {"resourceType": "aws:lambda:function", "resourceArns": [FUNCTION], "selectionMode": "ALL"}},
    "actions": {"delay": {"actionId": "aws:lambda:invocation-add-delay", "targets": {"Functions": "recommend"}}},
    "stopConditions": [{"source": "aws:cloudwatch:alarm", "value": "arn:aws:cloudwatch:us-west-2:123456789012:alarm:x"}],
}


def changed(change):
    template = copy.deepcopy(TEMPLATE)
    change(template)
    return template_problems(template, FUNCTION)


def test_the_expected_template_has_no_problems():
    assert template_problems(TEMPLATE, FUNCTION) == []


def test_another_function_is_a_problem():
    assert changed(lambda t: t["targets"]["recommend"]["resourceArns"].append(FUNCTION + "-other"))


def test_selection_by_tag_is_a_problem():
    def by_tag(t):
        t["targets"]["recommend"] = {"resourceType": "aws:lambda:function", "resourceTags": {"a": "b"}, "selectionMode": "ALL"}

    assert changed(by_tag)


def test_no_targets_is_a_problem():
    assert changed(lambda t: t["targets"].clear())


def test_an_action_of_another_service_is_a_problem():
    assert changed(lambda t: t["actions"]["delay"].update(actionId="aws:ec2:stop-instances"))


def test_missing_stop_condition_is_a_problem():
    assert changed(lambda t: t.update(stopConditions=[{"source": "none"}]))
    assert changed(lambda t: t.update(stopConditions=[]))
