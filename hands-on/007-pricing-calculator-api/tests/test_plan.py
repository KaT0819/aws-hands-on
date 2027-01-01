# 計画の JSON から、見積もりの対象になるリソースを取り出す処理の試験。
import pytest

from cost_gate.plan import read_resources


def change(address, actions, after=None, unknown=None, mode="managed", before=None):
    # 計画の JSON の resource_changes の 1 件を組み立てる。
    return {
        "address": address,
        "mode": mode,
        "type": address.split(".")[-2],
        "change": {"actions": actions, "before": before, "after": after, "after_unknown": unknown or {}},
    }


def plan(*changes, resources=(), **overrides):
    # 計画の JSON のうち、読み取りに使う項目だけを組み立てる。
    return {
        "complete": True,
        "errored": False,
        "resource_changes": list(changes),
        "configuration": {"root_module": {"resources": list(resources)}},
        **overrides,
    }


def test_reads_every_managed_resource(load_plan):
    addresses = [resource.address for resource in read_resources(load_plan("base"))]
    assert "aws_lambda_function.api" in addresses
    # データソース（data.aws_iam_policy_document.api）は、リソースを作らないので含めない。
    assert not any(address.startswith("data.") for address in addresses)


def test_keeps_unchanged_resources_and_drops_deleted_ones():
    # 月額は「変更のあとの環境全体」で見る。変更のないものは残し、消えるものは除く。
    resources = read_resources(
        plan(
            change("aws_eip.kept", ["no-op"], {}),
            change("aws_eip.removed", ["delete"], None),
            change("aws_eip.replaced", ["delete", "create"], {}),
        )
    )
    assert [resource.address for resource in resources] == ["aws_eip.kept", "aws_eip.replaced"]


@pytest.mark.parametrize("kind", ["aws_cloudwatch_log_group", "aws_lambda_layer_version"])
def test_deleted_resource_with_skip_destroy_is_left_behind(kind):
    # skip_destroy = true のリソースは、削除の計画でも AWS に残る。消えるものとして除かない。
    resources = read_resources(plan(change(f"{kind}.a", ["delete"], None, before={"skip_destroy": True})))
    assert [(resource.address, resource.left_behind) for resource in resources] == [(f"{kind}.a", True)]


@pytest.mark.parametrize("actions", [["delete", "create"], ["create", "delete"]])
def test_replaced_resource_with_skip_destroy_leaves_the_old_one(actions):
    # 置き換えでは、古いものが AWS に残り、新しいものも作られる。
    resources = read_resources(
        plan(change("aws_cloudwatch_log_group.a", actions, {"name": "new"}, before={"name": "old", "skip_destroy": True}))
    )
    assert [(resource.values["name"], resource.left_behind) for resource in resources] == [("old", True), ("new", False)]


@pytest.mark.parametrize(
    ("actions", "before", "after", "count"),
    [
        (["delete"], {"skip_destroy": False}, None, 0),
        (["delete"], {"skip_destroy": None}, None, 0),
        # 削除に使われるのは、変更の前の値。新しい側にだけ書いても、古いものは消える。
        (["delete", "create"], {"skip_destroy": False}, {"skip_destroy": True}, 1),
        # 削除しない変更では、何も残らない。
        (["no-op"], {"skip_destroy": True}, {"skip_destroy": True}, 1),
        (["update"], {"skip_destroy": True}, {"skip_destroy": False}, 1),
        (["create"], None, {"skip_destroy": True}, 1),
    ],
)
def test_nothing_is_left_behind_without_skipping_a_deletion(actions, before, after, count):
    resources = read_resources(plan(change("aws_cloudwatch_log_group.a", actions, after, before=before)))
    assert [resource.left_behind for resource in resources] == [False] * count


@pytest.mark.parametrize(
    "broken",
    [
        {"values": {}},  # 計画ではなく、状態の JSON を渡した場合
        plan(change("aws_eip.a", ["create"], {}), errored=True),  # 計画の途中で失敗した場合
        plan(change("aws_eip.a", ["create"], {}), complete=False),  # -target などで、一部だけを計画した場合
        {"complete": True, "errored": False, "configuration": {}},  # -refresh-only の計画。変更の一覧がない
        # removed ブロックで管理から外すだけの変更。AWS には残り、料金がかかり続ける
        plan(change("aws_eip.a", ["create"], {}), change("aws_nat_gateway.main", ["forget"], None)),
    ],
)
def test_rejects_a_json_that_is_not_a_complete_plan(broken):
    # 一部のリソースだけを見て「安い」と判定しないように、読み取りの時点で止める。
    with pytest.raises(ValueError):
        read_resources(broken)


def test_undecided_holds_only_settings_written_in_the_code():
    # 書いていない設定も after_unknown は true になる。コードに書いたのに値が決まっていないものだけを残す。
    resource = read_resources(
        plan(
            change("aws_eip.a", ["create"], {}, {"ipam_pool_id": True, "public_ip": True}),
            resources=[{"address": "aws_eip.a", "expressions": {"ipam_pool_id": {"references": ["x"]}}}],
        )
    )[0]
    assert resource.undecided == {"ipam_pool_id"}


def test_undecided_is_found_inside_modules_and_indexes():
    module = {"resources": [{"address": "aws_eip.a", "expressions": {"ipam_pool_id": {}}}]}
    resource = read_resources(
        plan(
            change('module.net["x.y"].aws_eip.a[0]', ["create"], {}, {"ipam_pool_id": True}),
            configuration={"root_module": {"module_calls": {"net": {"module": module}}}},
        )
    )[0]
    assert resource.undecided == {"ipam_pool_id"}


def test_undecided_is_found_inside_nested_blocks():
    # ブロックの中の一部だけが決まっていない場合も、そのブロックの名前を残す。
    unknown = {"ephemeral_storage": [{"size": True}]}
    resource = read_resources(
        plan(
            change("aws_lambda_function.a", ["create"], {}, unknown),
            resources=[{"address": "aws_lambda_function.a", "expressions": {"ephemeral_storage": [{}]}}],
        )
    )[0]
    assert resource.undecided == {"ephemeral_storage"}
