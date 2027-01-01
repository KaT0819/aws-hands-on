"""リソースと使用量を、料金の項目に置き換える対応表。AWS は呼ばない。

項目名（serviceCode、usageType、operation、単位）は、公開の料金表で確かめたもの（lookup_price.py で調べられる）。
"""

from dataclasses import dataclass
from decimal import Decimal

# 対応表の項目名は、オレゴンのもの。接頭辞がないと、API はエラーにせず、バージニア北部の単価で計算する。
REGION = "us-west-2"
PREFIX = "USW2-"

# 料金がかからないと決めたリソース。ここにも対応表にもない種類は「計算できない」として止める。
FREE = {
    "aws_iam_role": "IAM",
    "aws_iam_role_policy": "IAM",
    "aws_s3_bucket_public_access_block": "S3 の公開の設定",
    "aws_vpc": "VPC",
    "aws_subnet": "VPC",
    "aws_internet_gateway": "VPC（転送量は internet_out_gb で数える）",
    "aws_route_table": "VPC",
    "aws_route_table_association": "VPC",
    "aws_security_group": "VPC",
    "aws_vpc_security_group_ingress_rule": "VPC",
    "aws_db_subnet_group": "RDS のサブネットの組",
}

# 料金が変わる設定。何も指定しないか、ここに書いた値のときだけ計算できる。ほかの値なら「計算できない」として止める。
PRICE_SETTINGS = {
    "aws_lambda_function": {
        # 512 MB までは追加の料金がない。
        "ephemeral_storage": ([{"size": 512}],),
        "snap_start": (),
        "durable_config": (),
        "capacity_provider_config": (),
        "accelerator_config": (),
        "tenancy_config": (),
        # Active にすると、X-Ray の記録の料金が足される。
        "tracing_config": ([{"mode": "PassThrough"}],),
    },
    "aws_dynamodb_table": {
        "billing_mode": ("PAY_PER_REQUEST",),
        "table_class": ("STANDARD",),
        "global_secondary_index": (),
        "local_secondary_index": (),
        # 既定の値までは、追加の料金がない。
        "warm_throughput": ([{"read_units_per_second": 12000, "write_units_per_second": 4000}],),
        "replica": (),
        "global_table_witness": (),
        "point_in_time_recovery": (),
        "server_side_encryption": (),
        "stream_enabled": (),
        "import_table": (),
    },
    "aws_s3_bucket": {
        "acceleration_status": (),
        "replication_configuration": (),
        "lifecycle_rule": (),
    },
    "aws_cloudwatch_log_group": {"log_group_class": ("STANDARD",)},
    "aws_eip": {"public_ipv4_pool": ("amazon",), "ipam_pool_id": (), "customer_owned_ipv4_pool": ()},
    "aws_nat_gateway": {"availability_mode": ("zonal",)},
    "aws_db_instance": {
        "multi_az": (),
        "storage_type": ("gp3",),
        # gp3 の基本の性能（400 GiB 未満では 3,000 IOPS、125 MB/秒）までは、追加の料金がない。
        "iops": (3000,),
        "storage_throughput": (125,),
        "max_allocated_storage": (),
        "dedicated_log_volume": (),
        "performance_insights_enabled": (),
        "database_insights_mode": ("standard",),
        "monitoring_interval": (),
        "enabled_cloudwatch_logs_exports": (),
        # 公開すると、パブリック IPv4 アドレスの料金が足される。
        "publicly_accessible": (),
        "blue_green_update": (),
        "customer_owned_ip_enabled": (),
    },
}

# RDS の operation は、エンジンごとの番号で分かれる。
RDS_OPERATIONS = {
    "postgres": "CreateDBInstance:0014",
    "mysql": "CreateDBInstance:0002",
    "mariadb": "CreateDBInstance:0018",
}

# RDS の延長サポートを使わない設定の値。
EXTENDED_SUPPORT_OFF = "open-source-rds-extended-support-disabled"

# 量の段階で単価が変わる項目と、段階の始まり。API は段階ごとに積み上げないため、estimate.py で分けて計算する。
TIER_STARTS = {
    ("AmazonS3", PREFIX + "TimedStorage-ByteHrs"): (0, 51_200, 512_000),
    # 最初の 25 GB は 0 USD。
    ("AmazonDynamoDB", PREFIX + "TimedStorage-ByteHrs"): (0, 25),
    ("AWSDataTransfer", PREFIX + "DataTransfer-Out-Bytes"): (0, 10_240, 51_200, 153_600),
    ("AWSLambda", PREFIX + "Lambda-GB-Second"): (0, 6_000_000_000, 15_000_000_000),
    ("AWSLambda", PREFIX + "Lambda-GB-Second-ARM"): (0, 7_500_000_000, 18_750_000_000),
}


class Uncountable(Exception):
    """このリソースの額を、正しく計算できない。"""


@dataclass(frozen=True)
class UsageLine:
    """料金の項目 1 つ分の使用量。"""

    # この料金のもとになるリソースのアドレス。
    sources: tuple
    # 表に出す名前。
    label: str
    service_code: str
    usage_type: str
    operation: str
    # 料金の単位。API が返す単位と照合する。
    unit: str
    amount: Decimal


@dataclass(frozen=True)
class Problem:
    """額を計算できなかったものと、その理由。"""

    name: str
    reason: str


@dataclass(frozen=True)
class Classified:
    """リソースを 3 つに分けた結果。"""

    # 計算する項目。
    lines: list
    # 料金がかからないと決めたもの（アドレスと理由）。
    free: list
    # 計算できないもの。
    uncounted: list


def _number(table, name):
    # 書き忘れや負の数を 0 とみなすと、安く見えるため、計算できないものとして扱う。
    value = table.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or not Decimal(value).is_finite() or value < 0:
        raise Uncountable(f"使用量のファイルに、{name} の 0 以上の数がない")
    return Decimal(value)


def _is_disabled(value):
    # enabled = false のブロックは、ほかの設定が何であっても、追加の料金がない。
    blocks = value if isinstance(value, list) else []
    return bool(blocks) and all(isinstance(block, dict) and block.get("enabled") is False for block in blocks)


class _Reader:
    """リソース 1 つの、設定と使用量を読む。"""

    def __init__(self, resource, usage):
        self._resource = resource
        self._monthly = usage.get("resources", {}).get(resource.address, {})
        self._usage = usage

    def setting(self, name):
        # 値が決まっていない設定を「指定なし」とみなすと、追加の料金を見落とす。
        if name in self._resource.undecided:
            raise Uncountable(f"{name} の値が、計画の時点で決まっていない")
        return self._resource.values.get(name)

    def required(self, name):
        value = self.setting(name)
        if value is None:
            raise Uncountable(f"{name} の値が、計画からわからない")
        return value

    def monthly(self, name):
        return _number(self._monthly, name)

    def hours(self):
        return _number(self._usage, "hours_per_month")


# 種類ごとの対応。1 つのリソースから出る料金を、項目ごとに（名前、serviceCode、usageType、operation、単位、量）で返す。


def _lambda_function(read):
    # CPU の種類で、項目名と単価が分かれる。指定がなければ x86_64。
    suffix = {"x86_64": "", "arm64": "-ARM"}[(read.setting("architectures") or ["x86_64"])[0]]
    requests = read.monthly("requests")
    # 料金の単位は GB 秒。メモリ（MB）と平均の実行時間（ミリ秒）から直す。
    gb_seconds = requests * read.monthly("average_ms") / 1000 * read.required("memory_size") / 1024
    # x86_64 の項目だけ、料金表の単位が単数形の Request になっている。
    yield "Lambda のリクエスト", "AWSLambda", "Request" + suffix, "", "Requests" if suffix else "Request", requests
    yield "Lambda の実行時間", "AWSLambda", "Lambda-GB-Second" + suffix, "", "Lambda-GB-Second", gb_seconds


def _dynamodb_table(read):
    # 指定がないときの billing_mode は PROVISIONED で、別の料金になる。
    read.required("billing_mode")
    on_demand = "PayPerRequestThroughput"
    yield "DynamoDB の読み込み", "AmazonDynamoDB", "ReadRequestUnits", on_demand, "ReadRequestUnits", read.monthly("read_units")
    yield "DynamoDB の書き込み", "AmazonDynamoDB", "WriteRequestUnits", on_demand, "WriteRequestUnits", read.monthly("write_units")
    yield "DynamoDB の保存", "AmazonDynamoDB", "TimedStorage-ByteHrs", "", "GB-Mo", read.monthly("storage_gb")


def _s3_bucket(read):
    yield "S3 の保存", "AmazonS3", "TimedStorage-ByteHrs", "", "GB-Mo", read.monthly("storage_gb")
    yield "S3 の PUT など", "AmazonS3", "Requests-Tier1", "", "Requests", read.monthly("put_requests")
    yield "S3 の GET など", "AmazonS3", "Requests-Tier2", "", "Requests", read.monthly("get_requests")


def _log_group(read):
    yield "ログの取り込み", "AmazonCloudWatch", "DataProcessing-Bytes", "PutLogEvents", "GB", read.monthly("ingested_gb")
    yield "ログの保存", "AmazonCloudWatch", "TimedStorage-ByteHrs", "", "GB-Mo", read.monthly("stored_gb")


def _eip(read):
    # AmazonEC2 ではなく AmazonVPC の項目。使っていないアドレス（IdleAddress）も、単価は同じ。
    yield "パブリック IPv4 アドレス", "AmazonVPC", "PublicIPv4:InUseAddress", "", "Hrs", read.hours()


def _nat_gateway(read):
    yield "NAT ゲートウェイの時間", "AmazonEC2", "NatGateway-Hours", "NatGateway", "Hrs", read.hours()
    yield "NAT ゲートウェイのデータ処理", "AmazonEC2", "NatGateway-Bytes", "NatGateway", "GB", read.monthly("processed_gb")


def _db_instance(read):
    operation = RDS_OPERATIONS.get(read.required("engine"))
    if operation is None:
        raise Uncountable(f"engine が {read.required('engine')} の料金は、対応表にない")
    # 標準サポートが終わった版を使い続けると、延長サポートの料金が足される。書かなければ有効になるため、
    # 無効と書いてあるときだけ計算する。MariaDB には、この仕組みがない。
    if read.required("engine") != "mariadb" and read.setting("engine_lifecycle_support") != EXTENDED_SUPPORT_OFF:
        raise Uncountable(f"engine_lifecycle_support が {EXTENDED_SUPPORT_OFF} ではない")
    # 指定がないときの種類は、プロバイダーが決める。gp3 と決めつけない。
    read.required("storage_type")
    yield "RDS の時間", "AmazonRDS", "InstanceUsage:" + read.required("instance_class"), operation, "Hrs", read.hours()
    yield "RDS のストレージ", "AmazonRDS", "RDS:GP3-Storage", operation, "GB-Mo", Decimal(read.required("allocated_storage"))
    yield "RDS の追加のバックアップ", "AmazonRDS", "RDS:ChargedBackupUsage", operation, "GB-Mo", read.monthly("chargeable_backup_gb")
    # パスワードの管理を任せると、計画には出てこないシークレットが 1 つ作られる。
    if read.setting("manage_master_user_password"):
        yield "RDS のパスワードのシークレット", "AWSSecretsManager", "AWSSecretsManager-Secrets", "", "Secrets", Decimal(1)


HANDLERS = {
    "aws_lambda_function": _lambda_function,
    "aws_dynamodb_table": _dynamodb_table,
    "aws_s3_bucket": _s3_bucket,
    "aws_cloudwatch_log_group": _log_group,
    "aws_eip": _eip,
    "aws_nat_gateway": _nat_gateway,
    "aws_db_instance": _db_instance,
}


def _lines_of(resource, usage):
    if resource.type not in HANDLERS:
        raise Uncountable("対応表にないリソース")
    read = _Reader(resource, usage)
    # IAM などを除き、リソースの設定にはリージョンが入っている。
    if read.setting("region") != REGION:
        raise Uncountable(f"{REGION} 以外のリージョンの料金は、対応表にない")
    for name, accepted in PRICE_SETTINGS[resource.type].items():
        if _is_disabled(resource.values.get(name)):
            continue
        value = read.setting(name)
        # 指定なし、false、0、空の一覧は、追加の料金がない。
        if value and value not in accepted:
            raise Uncountable(f"{name} = {value} の料金は、対応表にない")
    # 途中で計算できなくなったときに、一部の項目だけを残さないよう、ここで一覧にする。
    return [
        UsageLine((resource.address,), label, service, PREFIX + usage_type, operation, unit, amount)
        for label, service, usage_type, operation, unit, amount in HANDLERS[resource.type](read)
    ]


def _shared_lines(usage):
    # インターネットへの転送は、アカウント全体の量で料金が決まる。
    # serviceCode を AmazonS3 にした同じ名前の項目もあるが、単価が 0 USD なので使わない。
    amount = _number(usage.get("shared", {}), "internet_out_gb")
    transfer = PREFIX + "DataTransfer-Out-Bytes"
    return [UsageLine(("shared",), "インターネットへの転送", "AWSDataTransfer", transfer, "", "GB", amount)]


def _merge(lines):
    # 無料分と段階は、合計の量に 1 回だけ効く。同じ項目を、リソースをまたいで 1 行にまとめる。
    merged = {}
    for line in lines:
        key = (line.service_code, line.usage_type, line.operation, line.unit)
        if key in merged:
            first = merged[key]
            line = UsageLine(first.sources + line.sources, first.label, *key, first.amount + line.amount)
        merged[key] = line
    return list(merged.values())


def classify(resources, usage):
    lines, free, uncounted = [], [], []
    for resource in resources:
        # 残ったものの使用量は、計画からも使用量のファイルからもわからない。種類を問わず、計算できないものとして扱う。
        if resource.left_behind:
            uncounted.append(Problem(resource.address, "skip_destroy が true のため、削除されずに AWS に残る"))
            continue
        if resource.type in FREE:
            free.append((resource.address, FREE[resource.type]))
            continue
        try:
            lines += _lines_of(resource, usage)
        except Uncountable as error:
            uncounted.append(Problem(resource.address, str(error)))
    try:
        lines += _shared_lines(usage)
    except Uncountable as error:
        uncounted.append(Problem("shared", str(error)))
    return Classified(_merge(lines), free, uncounted)
