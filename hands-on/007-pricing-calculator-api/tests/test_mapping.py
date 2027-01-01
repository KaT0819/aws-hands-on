# リソースを「計算する」「料金がかからない」「計算できない」に分ける処理の試験。
import dataclasses
from decimal import Decimal

import pytest

from cost_gate.mapping import TIER_STARTS, classify
from cost_gate.plan import Resource, read_resources


def sort_out(load_plan, usage, name):
    return classify(read_resources(load_plan(name)), usage)


def amounts(result):
    # 項目名ごとの量。試験で読みやすい形にする。
    return {line.usage_type: line.amount for line in result.lines}


def rds(**changes):
    # 計算できる構成の RDS。引数で一部の設定を変える。
    values = {
        "region": "us-west-2", "engine": "postgres", "instance_class": "db.t4g.micro",
        "storage_type": "gp3", "allocated_storage": 20, "manage_master_user_password": True,
        "engine_lifecycle_support": "open-source-rds-extended-support-disabled",
    }
    return Resource("aws_db_instance.main[0]", "aws_db_instance", values | changes, frozenset())


def test_base_plan_has_nothing_uncounted(load_plan, usage):
    result = sort_out(load_plan, usage, "base")
    assert result.uncounted == []
    assert {address for address, _ in result.free} == {
        "aws_iam_role.api", "aws_iam_role_policy.api", "aws_s3_bucket_public_access_block.files",
    }


def test_base_plan_maps_every_charge(load_plan, usage):
    # 項目名と使用量の取り違え（PUT と GET、読み込みと書き込みなど）を見つけるため、すべての組を並べる。
    # ログは、取り込みと保存の量が同じ 1 GB なので、片方を変えて見分ける。
    usage["resources"]["aws_cloudwatch_log_group.api"]["stored_gb"] = 2
    got = {(line.service_code, line.usage_type, line.operation, line.unit, int(line.amount))
           for line in sort_out(load_plan, usage, "base").lines}
    assert got == {
        ("AWSLambda", "USW2-Request-ARM", "", "Requests", 100_000),
        ("AWSLambda", "USW2-Lambda-GB-Second-ARM", "", "Lambda-GB-Second", 5_000),
        ("AmazonDynamoDB", "USW2-ReadRequestUnits", "PayPerRequestThroughput", "ReadRequestUnits", 200_000),
        ("AmazonDynamoDB", "USW2-WriteRequestUnits", "PayPerRequestThroughput", "WriteRequestUnits", 100_000),
        ("AmazonDynamoDB", "USW2-TimedStorage-ByteHrs", "", "GB-Mo", 1),
        ("AmazonS3", "USW2-TimedStorage-ByteHrs", "", "GB-Mo", 10),
        ("AmazonS3", "USW2-Requests-Tier1", "", "Requests", 10_000),
        ("AmazonS3", "USW2-Requests-Tier2", "", "Requests", 100_000),
        ("AmazonCloudWatch", "USW2-DataProcessing-Bytes", "PutLogEvents", "GB", 1),
        ("AmazonCloudWatch", "USW2-TimedStorage-ByteHrs", "", "GB-Mo", 2),
        ("AWSDataTransfer", "USW2-DataTransfer-Out-Bytes", "", "GB", 5),
    }


def test_lambda_time_is_memory_times_duration(load_plan, usage):
    # 100,000 回 × 0.2 秒 × 256 MB（0.25 GB）= 5,000 GB 秒
    got = amounts(sort_out(load_plan, usage, "base"))
    assert got["USW2-Request-ARM"] == 100_000
    assert got["USW2-Lambda-GB-Second-ARM"] == 5_000


def test_over_limit_plan_keeps_every_charge_of_nat_and_rds(load_plan, usage):
    # 1 つのリソースから出る複数の料金を、1 つも落とさない。
    result = sort_out(load_plan, usage, "over-limit")
    assert result.uncounted == []
    got = {(line.service_code, line.usage_type, line.operation, line.unit): line.amount for line in result.lines}
    assert got[("AmazonEC2", "USW2-NatGateway-Hours", "NatGateway", "Hrs")] == 730
    assert got[("AmazonEC2", "USW2-NatGateway-Bytes", "NatGateway", "GB")] == 10
    assert got[("AmazonVPC", "USW2-PublicIPv4:InUseAddress", "", "Hrs")] == 730
    assert got[("AmazonRDS", "USW2-InstanceUsage:db.t4g.micro", "CreateDBInstance:0014", "Hrs")] == 730
    assert got[("AmazonRDS", "USW2-RDS:GP3-Storage", "CreateDBInstance:0014", "GB-Mo")] == 20
    assert got[("AmazonRDS", "USW2-RDS:ChargedBackupUsage", "CreateDBInstance:0014", "GB-Mo")] == 0
    # manage_master_user_password が作るシークレット。計画には、リソースとして出てこない。
    assert got[("AWSSecretsManager", "USW2-AWSSecretsManager-Secrets", "", "Secrets")] == 1


def test_secret_is_not_counted_without_managed_password(usage):
    result = classify([rds(manage_master_user_password=None)], usage)
    assert "USW2-AWSSecretsManager-Secrets" not in amounts(result)


def test_unlisted_resource_type_is_uncounted(load_plan, usage):
    result = sort_out(load_plan, usage, "unsupported")
    assert [problem.name for problem in result.uncounted] == ["aws_kinesis_stream.events[0]"]


# 追加の料金がかかる設定。対応表の側の一覧を使わず、種類と値をここに並べる（一覧から消えたことに気づくため）。
PRICED_SETTINGS = [
    ("aws_lambda_function", "ephemeral_storage", [{"size": 10240}]),
    ("aws_lambda_function", "snap_start", [{"apply_on": "PublishedVersions"}]),
    ("aws_lambda_function", "durable_config", [{"execution_timeout": 60}]),
    ("aws_lambda_function", "capacity_provider_config", [{"lambda_managed_instances_capacity_provider_config": []}]),
    ("aws_lambda_function", "accelerator_config", [{"count": 1}]),
    ("aws_lambda_function", "tenancy_config", [{"tenant_isolation_mode": "PER_TENANT"}]),
    ("aws_lambda_function", "tracing_config", [{"mode": "Active"}]),
    ("aws_dynamodb_table", "billing_mode", "PROVISIONED"),
    ("aws_dynamodb_table", "billing_mode", None),
    ("aws_dynamodb_table", "table_class", "STANDARD_INFREQUENT_ACCESS"),
    ("aws_dynamodb_table", "global_secondary_index", [{"name": "by-date"}]),
    ("aws_dynamodb_table", "local_secondary_index", [{"name": "by-date", "projection_type": "ALL"}]),
    ("aws_dynamodb_table", "warm_throughput", [{"read_units_per_second": 100_000, "write_units_per_second": 100_000}]),
    ("aws_dynamodb_table", "replica", [{"region_name": "us-east-1"}]),
    ("aws_dynamodb_table", "global_table_witness", [{"region_name": "us-east-1"}]),
    ("aws_dynamodb_table", "point_in_time_recovery", [{"enabled": True, "recovery_period_in_days": 35}]),
    ("aws_dynamodb_table", "server_side_encryption", [{"enabled": True}]),
    ("aws_dynamodb_table", "stream_enabled", True),
    ("aws_dynamodb_table", "import_table", [{"input_format": "CSV"}]),
    ("aws_s3_bucket", "acceleration_status", "Enabled"),
    ("aws_s3_bucket", "replication_configuration", [{"role": "x"}]),
    ("aws_s3_bucket", "lifecycle_rule", [{"enabled": True}]),
    ("aws_cloudwatch_log_group", "log_group_class", "INFREQUENT_ACCESS"),
    ("aws_eip", "public_ipv4_pool", "ipv4pool-ec2-x"),
    ("aws_eip", "ipam_pool_id", "ipam-pool-x"),
    ("aws_eip", "customer_owned_ipv4_pool", "ipv4pool-coip-x"),
    ("aws_nat_gateway", "availability_mode", "regional"),
    ("aws_db_instance", "multi_az", True),
    ("aws_db_instance", "storage_type", "io2"),
    ("aws_db_instance", "storage_type", None),
    ("aws_db_instance", "iops", 12000),
    ("aws_db_instance", "storage_throughput", 500),
    ("aws_db_instance", "max_allocated_storage", 100),
    ("aws_db_instance", "dedicated_log_volume", True),
    ("aws_db_instance", "performance_insights_enabled", True),
    ("aws_db_instance", "database_insights_mode", "advanced"),
    ("aws_db_instance", "monitoring_interval", 60),
    ("aws_db_instance", "enabled_cloudwatch_logs_exports", ["postgresql"]),
    ("aws_db_instance", "publicly_accessible", True),
    ("aws_db_instance", "blue_green_update", [{"enabled": True}]),
    ("aws_db_instance", "customer_owned_ip_enabled", True),
    ("aws_db_instance", "engine", "oracle-ee"),
    ("aws_db_instance", "instance_class", None),
    # 延長サポートは、書かなければ有効になる。標準サポートが終わった版では、時間あたりの料金が足される。
    ("aws_db_instance", "engine_lifecycle_support", None),
    ("aws_db_instance", "engine_lifecycle_support", "open-source-rds-extended-support"),
]


def first_of(load_plan, resource_type):
    # 計算できる構成のリソースを、見本の計画から 1 つ取り出す。
    return next(r for r in read_resources(load_plan("over-limit")) if r.type == resource_type)


@pytest.mark.parametrize(("resource_type", "name", "value"), PRICED_SETTINGS)
def test_settings_that_change_the_price_are_uncounted(load_plan, usage, resource_type, name, value):
    # 基本の料金だけで計算すると安く見える設定は、額を出さずに名前を残す。
    resource = first_of(load_plan, resource_type)
    # 変える前は計算できることを、先に確かめる。
    assert classify([resource], usage).uncounted == []
    result = classify([dataclasses.replace(resource, values=resource.values | {name: value})], usage)
    assert [problem.name for problem in result.uncounted] == [resource.address]
    # 一部の行だけが合計に入らないようにする。
    assert not any(resource.address in line.sources for line in result.lines)


def test_extended_support_does_not_apply_to_mariadb(usage):
    # RDS for MariaDB には延長サポートがなく、この設定も使えない。
    assert classify([rds(engine="mariadb", engine_lifecycle_support=None)], usage).uncounted == []


def test_default_values_of_an_existing_resource_are_accepted(usage):
    # 作成済みのリソースでは、書いていない設定にも既定の値が入る。
    result = classify([rds(iops=3000, storage_throughput=125, database_insights_mode="standard")], usage)
    assert result.uncounted == []


@pytest.mark.parametrize("undecided", [frozenset(), frozenset({"point_in_time_recovery"})])
def test_disabled_block_is_accepted_whatever_else_it_holds(load_plan, usage, undecided):
    # 無効にした機能の細かい設定は、料金に関係がない。作成済みの表には 0 が入り、新しい表では値が決まっていない。
    table = first_of(load_plan, "aws_dynamodb_table")
    block = {"point_in_time_recovery": [{"enabled": False, "recovery_period_in_days": 0}]}
    table = dataclasses.replace(table, values=table.values | block, undecided=undecided)
    assert classify([table], usage).uncounted == []


def test_default_capacity_of_an_existing_table_is_accepted(load_plan, usage):
    table = first_of(load_plan, "aws_dynamodb_table")
    warm = {"warm_throughput": [{"read_units_per_second": 12000, "write_units_per_second": 4000}]}
    assert classify([dataclasses.replace(table, values=table.values | warm)], usage).uncounted == []


@pytest.mark.parametrize("name", ["instance_class", "multi_az"])
def test_undecided_price_setting_is_uncounted(usage, name):
    # multi_az のように、値がなければ追加の料金なしとみなす設定でも、「まだ決まっていない」なら止める。
    resource = dataclasses.replace(rds(), undecided=frozenset({name}))
    assert [problem.name for problem in classify([resource], usage).uncounted] == ["aws_db_instance.main[0]"]


def test_resource_in_another_region_is_uncounted(usage):
    # 項目名がオレゴンのものなので、ほかのリージョンのリソースにオレゴンの単価を当てない。
    assert [p.name for p in classify([rds(region="ap-northeast-1")], usage).uncounted] == ["aws_db_instance.main[0]"]


@pytest.mark.parametrize("bad", [None, -1, "10", True])
def test_missing_or_broken_usage_is_uncounted(load_plan, usage, bad):
    # 使用量を書き忘れたリソースを、0 として計算しない。
    usage["resources"]["aws_s3_bucket.files"]["storage_gb"] = bad
    result = sort_out(load_plan, usage, "base")
    assert [problem.name for problem in result.uncounted] == ["aws_s3_bucket.files"]


def test_missing_shared_usage_is_uncounted(usage):
    del usage["shared"]["internet_out_gb"]
    assert [problem.name for problem in classify([], usage).uncounted] == ["shared"]


def test_same_charge_from_two_resources_is_merged(load_plan, usage):
    # 無料分と段階は、リソースごとではなくアカウントの合計の量に効く。そのため、同じ項目は 1 行にまとめる。
    table = next(r for r in read_resources(load_plan("base")) if r.type == "aws_dynamodb_table")
    usage["resources"]["aws_dynamodb_table.other"] = usage["resources"][table.address] | {"storage_gb": Decimal(20)}
    usage["resources"][table.address]["storage_gb"] = Decimal(20)
    result = classify([table, dataclasses.replace(table, address="aws_dynamodb_table.other")], usage)
    lines = [line for line in result.lines if line.usage_type == "USW2-TimedStorage-ByteHrs"]
    assert [(line.amount, line.sources) for line in lines] == [
        (40, ("aws_dynamodb_table.items", "aws_dynamodb_table.other"))
    ]


# 対応表にある種類、料金がかからないと決めた種類、どちらにもない種類。
@pytest.mark.parametrize(
    "kind", ["aws_cloudwatch_log_group", "aws_s3_bucket_public_access_block", "aws_lambda_layer_version"]
)
def test_resource_left_behind_is_uncounted_whatever_its_type(usage, kind):
    result = classify([Resource(f"{kind}.a", kind, {"skip_destroy": True}, frozenset(), left_behind=True)], usage)
    assert [problem.name for problem in result.uncounted] == [f"{kind}.a"]
    assert "skip_destroy" in result.uncounted[0].reason
    assert result.free == []


def test_internet_transfer_uses_the_service_code_that_has_a_price(usage):
    # AmazonS3 にも同じ名前の項目があり、そちらの単価は 0 USD になっている。
    assert [(line.service_code, line.amount) for line in classify([], usage).lines] == [("AWSDataTransfer", 5)]


def test_x86_lambda_uses_other_names(load_plan, usage):
    function = next(r for r in read_resources(load_plan("base")) if r.type == "aws_lambda_function")
    x86 = dataclasses.replace(function, values=function.values | {"architectures": ["x86_64"]})
    units = {line.usage_type: line.unit for line in classify([x86], usage).lines}
    assert units["USW2-Request"] == "Request" and units["USW2-Lambda-GB-Second"] == "Lambda-GB-Second"


def test_tier_starts_match_the_price_list_for_every_tiered_item():
    # 料金表（オレゴン）で確かめた段階の始まり。lookup_price.py で調べ直せる。
    assert TIER_STARTS == {
        ("AmazonS3", "USW2-TimedStorage-ByteHrs"): (0, 50 * 1024, 500 * 1024),
        ("AmazonDynamoDB", "USW2-TimedStorage-ByteHrs"): (0, 25),
        ("AWSDataTransfer", "USW2-DataTransfer-Out-Bytes"): (0, 10 * 1024, 50 * 1024, 150 * 1024),
        ("AWSLambda", "USW2-Lambda-GB-Second"): (0, 6_000_000_000, 15_000_000_000),
        ("AWSLambda", "USW2-Lambda-GB-Second-ARM"): (0, 7_500_000_000, 18_750_000_000),
    }
