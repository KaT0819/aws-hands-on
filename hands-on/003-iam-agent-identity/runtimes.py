"""AgentCore Runtime を 2 つ、作成・表示・削除する。

使い方:
    python runtimes.py create   同じ実行ロールとテンプレートで、Runtime A と B を作る
    python runtimes.py show     Runtime の ID、状態、テンプレート、識別子を表示する
    python runtimes.py delete --yes   Runtime と、Runtime が作ったロググループを削除する

Terraform の AWS プロバイダーの Runtime のリソースに、テンプレートを渡す引数がないため、boto3 で作る。
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 引数の解釈に使う。
import argparse
# 終了コードを返すために使う。
import sys
# 状態の変化を待つために使う。
import time

# boto3 が返すエラーの型。
from botocore.exceptions import ClientError

# ARN と識別子を組み立てる処理。
from agent_identity import naming
# セッション、設定、表示の共通の処理。
from common import aws_session, load_settings, say, show

# 状態の確認の間隔（秒）と、待つ回数の上限。V2 の作成は数分かかる。
POLL_SECONDS = 15
POLL_LIMIT = 80


def find_runtime(control, name: str) -> dict | None:
    """名前が完全に一致する Runtime を 1 つ返す。なければ None。"""
    for page in control.get_paginator("list_agent_runtimes").paginate():
        for runtime in page.get("agentRuntimes", []):
            # 名前の前方一致ではなく、完全一致で選ぶ（ほかの Runtime を対象にしないため）。
            if runtime["agentRuntimeName"] == name:
                return runtime
    return None


def create(control, settings) -> None:
    """Runtime A と B を作る。違いは名前だけで、実行ロール、イメージ、テンプレートは同じにする。"""
    template_arn = naming.template_arn(settings.account_id, settings.template_name)
    for name in settings.runtime_names:
        # 同じ名前の Runtime がある場合は、作り直さない。
        if find_runtime(control, name) is not None:
            say(f"Runtime {name} はすでにある。作成を省く。")
            continue
        response = control.create_agent_runtime(
            agentRuntimeName=name,
            description="Hands-on 003: reads one S3 object with and without the agent identity",
            # ECR に push したコンテナイメージ。
            agentRuntimeArtifact={"containerConfiguration": {"containerUri": settings.image_uri}},
            # A と B で同じ実行ロールを使う。
            roleArn=settings.execution_role_arn,
            # VPC を使わず、パブリックのネットワークで動かす。
            networkConfiguration={"networkMode": "PUBLIC"},
            # エージェントの ID は、プラットフォームのバージョン V2 で使える。
            platformVersion="V2",
            # イメージに合わせて、CPU を ARM64 にする。
            cpuConfigurations=[{"architecture": "ARM64"}],
            # /invocations を HTTP で呼ぶ。
            protocolConfiguration={"serverProtocol": "HTTP"},
            # ワークロード ID テンプレート。これを渡すと、呼び出しにエージェントの ID が付く。作成後に外すことはできない。
            workloadIdentityTemplateArn=template_arn,
            # エージェントが読むオブジェクトの場所。
            environmentVariables={"BUCKET_NAME": settings.bucket_name, "OBJECT_KEY": settings.object_key},
            # 費用を抑えるため、呼び出しがない状態が 60 秒続いたらセッションを終える。最長でも 10 分で終える。
            lifecycleConfiguration={"idleRuntimeSessionTimeout": 60, "maxLifetime": 600},
        )
        show(f"Runtime {name} の作成を開始した", _without_metadata(response))

    # 2 つとも READY になるまで待つ。
    for name in settings.runtime_names:
        _wait_until_ready(control, name)


def _wait_until_ready(control, name: str) -> None:
    """Runtime の状態が READY になるまで待つ。失敗の状態になったら、理由を表示して止める。"""
    for _ in range(POLL_LIMIT):
        runtime = find_runtime(control, name)
        detail = control.get_agent_runtime(agentRuntimeId=runtime["agentRuntimeId"])
        status = detail["status"]
        say(f"Runtime {name}: {status}")
        if status == "READY":
            return
        if status.endswith("FAILED"):
            sys.exit(f"Runtime {name} の作成に失敗した: {detail.get('failureReason')}")
        time.sleep(POLL_SECONDS)
    sys.exit(f"Runtime {name} が READY にならなかった。")


def describe(control, settings, region: str) -> None:
    """Runtime ごとに、設定と、テンプレートから決まる識別子を表示する。"""
    for name in settings.runtime_names:
        runtime = find_runtime(control, name)
        if runtime is None:
            say(f"Runtime {name} はない。")
            continue
        detail = control.get_agent_runtime(agentRuntimeId=runtime["agentRuntimeId"])
        show(
            f"Runtime {name}",
            {
                "agentRuntimeId": detail["agentRuntimeId"],
                "status": detail["status"],
                "platformVersion": detail.get("platformVersion"),
                "cpuConfigurations": detail.get("cpuConfigurations"),
                "networkMode": detail["networkConfiguration"]["networkMode"],
                "roleArn": detail["roleArn"],
                "workloadIdentityTemplateArn": detail.get("workloadIdentityTemplateArn"),
                # AgentCore Identity のワークロード ID。テンプレートを使う Runtime には作られない。
                "workloadIdentityDetails": detail.get("workloadIdentityDetails"),
                # API の応答には識別子が含まれないため、テンプレート定義の形式から組み立てて示す。
                "識別子（形式から組み立てた値）": naming.subject(settings.account_id, region, name, detail["agentRuntimeId"]),
            },
        )


def delete(control, logs, settings) -> None:
    """Runtime を削除し、Runtime が自動で作ったロググループも削除する。"""
    # 1. 削除の前に、Runtime の ID を控える（ロググループの名前に ID が入っているため）。
    targets = {name: find_runtime(control, name) for name in settings.runtime_names}

    # 2. Runtime を削除する。
    for name, runtime in targets.items():
        if runtime is None:
            say(f"Runtime {name} はない。")
            continue
        control.delete_agent_runtime(agentRuntimeId=runtime["agentRuntimeId"])
        say(f"Runtime {name}（{runtime['agentRuntimeId']}）の削除を開始した。")

    # 3. 一覧から消えるまで待つ。
    for name in settings.runtime_names:
        for _ in range(POLL_LIMIT):
            if find_runtime(control, name) is None:
                say(f"Runtime {name} は残っていない。")
                break
            time.sleep(POLL_SECONDS)
        else:
            say(f"Runtime {name} が残っている。状態を確かめること。")

    # 4. ロググループを、正確な名前で 1 つずつ削除する。名前の接頭辞での一括削除はしない。
    for name, runtime in targets.items():
        if runtime is None:
            continue
        group = naming.log_group_name(runtime["agentRuntimeId"])
        try:
            logs.delete_log_group(logGroupName=group)
            say(f"ロググループを削除した: {group}")
        except ClientError as error:
            if error.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
            say(f"ロググループはない: {group}")


def _without_metadata(response: dict) -> dict:
    """応答から、HTTP のヘッダーなどの付帯情報を除く。"""
    return {key: value for key, value in response.items() if key != "ResponseMetadata"}


def main() -> int:
    """引数を読み、create、show、delete のどれかを実行する。"""
    parser = argparse.ArgumentParser(description="AgentCore Runtime を 2 つ、作成・表示・削除する。")
    parser.add_argument("command", choices=["create", "show", "delete"])
    parser.add_argument("--yes", action="store_true", help="delete のときに、削除を実行する")
    args = parser.parse_args()

    settings = load_settings()
    session = aws_session()
    # Runtime の作成と削除は、制御プレーンの API（bedrock-agentcore-control）で行う。
    control = session.client("bedrock-agentcore-control")

    if args.command == "create":
        create(control, settings)
    elif args.command == "show":
        describe(control, settings, session.region_name)
    else:
        # 削除の対象を先に表示する。--yes がなければ、表示だけで終わる。
        say(f"削除の対象: Runtime {'、'.join(settings.runtime_names)} と、それぞれのロググループ")
        if not args.yes:
            say("削除するには --yes を付けて実行する。")
            return 1
        delete(control, session.client("logs"), settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
