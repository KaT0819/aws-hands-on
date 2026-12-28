"""識別子と ARN を組み立てる処理のテスト。"""

import pytest

from agent_identity import naming

ACCOUNT = "111122223333"
REGION = "us-west-2"


def test_trust_domain_is_account_dot_aws_internal():
    assert naming.trust_domain(ACCOUNT) == "111122223333.aws.internal"


def test_provider_arn():
    assert naming.provider_arn(ACCOUNT, "p1") == "arn:aws:iam::111122223333:workload-identity-provider/p1"


def test_template_arn():
    assert naming.template_arn(ACCOUNT, "t1") == "arn:aws:iam::111122223333:workload-identity-template/t1"


def test_definition_arn_for_runtime_default():
    assert naming.RUNTIME_DEFINITION_ARN == (
        "arn:aws:iam::aws:workload-identity-template-definition/"
        "bedrock-agentcore.amazonaws.com/runtime/account-provider-default:1"
    )


def test_subject_contains_region_name_and_id():
    assert naming.subject(ACCOUNT, REGION, "agentA", "agentA-a1b2c3d4e5") == (
        "spiffe://111122223333.aws.internal/us-west-2/bedrock-agentcore/runtime/agentA/agentA-a1b2c3d4e5"
    )


def test_subject_pattern_matches_every_runtime_of_the_name():
    assert naming.subject_pattern(ACCOUNT, REGION, "agentA") == (
        "spiffe://111122223333.aws.internal/us-west-2/bedrock-agentcore/runtime/agentA/agentA-*"
    )


def test_log_group_name():
    assert naming.log_group_name("agentA-a1b2c3d4e5") == "/aws/bedrock-agentcore/runtimes/agentA-a1b2c3d4e5-DEFAULT"


@pytest.mark.parametrize("name", ["agent-a", "1agent", "", "a" * 49, "agent a"])
def test_runtime_name_rejects_names_the_service_does_not_accept(name):
    with pytest.raises(ValueError):
        naming.validate_runtime_name(name)


@pytest.mark.parametrize("name", ["agentA", "handson003_agent_a", "a" * 48])
def test_runtime_name_accepts_letters_digits_underscore(name):
    assert naming.validate_runtime_name(name) == name


def test_session_id_is_at_least_33_characters_and_differs_per_call():
    first = naming.new_session_id("agent_a")
    second = naming.new_session_id("agent_a")
    assert len(first) >= 33
    assert first != second
    assert first.startswith("agent_a-")
