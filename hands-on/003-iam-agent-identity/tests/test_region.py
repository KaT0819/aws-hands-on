"""環境変数からリージョンを決める処理のテスト。"""

from agent_identity import region


def test_aws_region_alone_is_used():
    # README の手順（export AWS_REGION=us-west-2）だけを行った場合。
    assert region.resolve_region({"AWS_REGION": "us-west-2"}) == "us-west-2"


def test_aws_default_region_alone_is_used():
    assert region.resolve_region({"AWS_DEFAULT_REGION": "us-east-1"}) == "us-east-1"


def test_aws_region_wins_when_both_are_set_and_differ():
    # Terraform の AWS プロバイダーと同じ順（AWS_REGION が先）にする。
    env = {"AWS_REGION": "us-west-2", "AWS_DEFAULT_REGION": "ap-northeast-1"}
    assert region.resolve_region(env) == "us-west-2"


def test_empty_aws_region_falls_back_to_aws_default_region():
    env = {"AWS_REGION": "", "AWS_DEFAULT_REGION": "us-east-1"}
    assert region.resolve_region(env) == "us-east-1"


def test_none_when_neither_is_set():
    assert region.resolve_region({}) is None
    assert region.resolve_region({"AWS_REGION": "", "AWS_DEFAULT_REGION": ""}) is None
