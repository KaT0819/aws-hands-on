# AWS を呼ぶ処理。商品ページの関数の呼び出しと、FIS の実験の開始・確認・停止。
import json
import os
import time
import uuid

import boto3
from botocore.config import Config

from fis_check.calls import call_from_response

# 実験が終わったときの状態。
FINISHED = {"completed", "stopped", "failed", "cancelled"}


class Aws:
    def __init__(self, page_function_name):
        self.page_function_name = page_function_name
        # 失敗と遅さをそのまま測るため、SDK の再試行を止める。
        config = Config(read_timeout=30, retries={"total_max_attempts": 1})
        # boto3 は環境変数 AWS_REGION を読まないため、ここで渡す。なければ、プロファイルの設定を使う。
        region = os.environ.get("AWS_REGION") or None
        self.lambda_ = boto3.client("lambda", region_name=region, config=config)
        self.fis = boto3.client("fis", region_name=region)
        self.cloudwatch = boto3.client("cloudwatch", region_name=region)

    def show_page(self, strategy):
        """商品ページの関数を 1 回呼び、結果を Call で返す。"""
        started_at = time.time()
        response = self.lambda_.invoke(
            FunctionName=self.page_function_name,
            # 関数の実行時間を読むために、ログの末尾を応答に付けてもらう。
            LogType="Tail",
            Payload=json.dumps({"productId": "P-100", "strategy": strategy}),
        )
        payload = response["Payload"].read()
        return call_from_response(
            strategy=strategy,
            started_at=started_at,
            client_ms=round((time.time() - started_at) * 1000, 1),
            log_result=response["LogResult"],
            function_error=response.get("FunctionError"),
            payload=payload,
        )

    def template(self, template_id):
        return self.fis.get_experiment_template(id=template_id)["experimentTemplate"]

    def start(self, template_id):
        """実験を始め、実験の ID を返す。"""
        # clientToken は、通信の失敗で送り直したときに、実験が 2 つ始まるのを防ぐ。
        response = self.fis.start_experiment(clientToken=str(uuid.uuid4()), experimentTemplateId=template_id)
        return response["experiment"]["id"]

    def experiment(self, experiment_id):
        return self.fis.get_experiment(id=experiment_id)["experiment"]

    def stop(self, experiment_id):
        self.fis.stop_experiment(id=experiment_id)

    def alarm_state(self, alarm_arn):
        """アラームの今の状態（OK、ALARM、INSUFFICIENT_DATA）を返す。"""
        name = alarm_arn.split(":alarm:", 1)[1]
        return self.cloudwatch.describe_alarms(AlarmNames=[name])["MetricAlarms"][0]["StateValue"]

    def alarm_fired_at(self, alarm_arn, since):
        """since（UNIX 時間）のあとに、アラームが最初に ALARM になった時刻を返す。なければ None。"""
        name = alarm_arn.split(":alarm:", 1)[1]
        history = self.cloudwatch.describe_alarm_history(AlarmName=name, HistoryItemType="StateUpdate", ScanBy="TimestampAscending")
        for item in history["AlarmHistoryItems"]:
            new_state = json.loads(item["HistoryData"])["newState"]["stateValue"]
            if new_state == "ALARM" and item["Timestamp"].timestamp() >= since:
                return item["Timestamp"].timestamp()
        return None
