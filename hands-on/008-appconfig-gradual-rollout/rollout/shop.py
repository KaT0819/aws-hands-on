"""注文の関数、AppConfig の公開、CloudWatch のアラームを呼ぶ部分。"""

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone

from botocore.exceptions import ClientError

from rollout import orders, sender


@dataclass(frozen=True)
class Outputs:
    """Terraform の出力のうち、スクリプトが使う値。"""

    function_name: str
    alarm_name: str
    application_id: str
    environment_id: str
    configuration_profile_id: str
    config_versions: dict
    strategies: dict


def parse_outputs(raw):
    # 足りない出力があれば、その名前を示して止める。
    missing = [name for name in Outputs.__annotations__ if name not in raw]
    if missing:
        raise ValueError(f"Terraform の出力がありません（apply が必要です）: {', '.join(missing)}")
    return Outputs(**{name: raw[name]["value"] for name in Outputs.__annotations__})


def load_outputs(directory="infra"):
    # リソースの ID をコードに書かず、Terraform の出力から受け取る。
    result = subprocess.run(["terraform", f"-chdir={directory}", "output", "-json"],
                            check=True, capture_output=True, text=True)
    return parse_outputs(json.loads(result.stdout))


class Shop:
    """boto3 のクライアントをまとめ、注文と公開の操作を提供する。"""

    def __init__(self, outputs, aws_lambda, appconfig, cloudwatch):
        self.outputs = outputs
        self.aws_lambda = aws_lambda
        self.appconfig = appconfig
        self.cloudwatch = cloudwatch

    def order(self, user, use_entity_id, rollout_name=None):
        # 注文 1 件を、関数の同期の呼び出しで送る。
        try:
            response = self.aws_lambda.invoke(
                FunctionName=self.outputs.function_name,
                Payload=json.dumps(orders.payload(user, use_entity_id, rollout_name)).encode(),
            )
        except ClientError as error:
            # 同時実行の上限に当たった場合だけ、記録に残して続ける。ほかのエラーは、そのまま止める。
            if error.response["Error"]["Code"] == "TooManyRequestsException":
                return sender.Reply("throttled")
            raise
        return sender.parse_reply(response.get("FunctionError"), json.load(response["Payload"]))

    def _deployment_key(self, number):
        # 公開 1 回を指す値の組。
        return {"ApplicationId": self.outputs.application_id, "EnvironmentId": self.outputs.environment_id,
                "DeploymentNumber": number}

    def start(self, version, strategy):
        # 設定の版と公開の戦略を、名前で選んで公開を始める。
        response = self.appconfig.start_deployment(
            ApplicationId=self.outputs.application_id,
            EnvironmentId=self.outputs.environment_id,
            ConfigurationProfileId=self.outputs.configuration_profile_id,
            ConfigurationVersion=str(self.outputs.config_versions[version]),
            DeploymentStrategyId=self.outputs.strategies[strategy],
        )
        return response["DeploymentNumber"]

    def deployment(self, number):
        # 公開の状態と、設定を受け取る割合を読む。
        response = self.appconfig.get_deployment(**self._deployment_key(number))
        return response["State"], response.get("PercentageComplete") or 0

    def event_log(self, number):
        # 公開の記録を読み、時刻をエポック秒にそろえる。
        log = self.appconfig.get_deployment(**self._deployment_key(number)).get("EventLog", [])
        return [{**row, "OccurredAt": row["OccurredAt"].timestamp()} for row in log]

    def alarm_state(self):
        # アラームの今の状態（OK、ALARM、INSUFFICIENT_DATA）を読む。
        response = self.cloudwatch.describe_alarms(AlarmNames=[self.outputs.alarm_name])
        return response["MetricAlarms"][0]["StateValue"]

    def alarm_history(self, since):
        # 公開の開始のあとに、アラームの状態が変わった記録を、古い順に読む。
        response = self.cloudwatch.describe_alarm_history(
            AlarmName=self.outputs.alarm_name, HistoryItemType="StateUpdate",
            StartDate=datetime.fromtimestamp(since, timezone.utc), EndDate=datetime.now(timezone.utc),
            ScanBy="TimestampAscending",
        )
        return [(item["Timestamp"].timestamp(), item["HistorySummary"]) for item in response["AlarmHistoryItems"]]
