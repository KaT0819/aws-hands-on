"""IAM のワークロード ID プロバイダーとテンプレートを、作成・表示・削除する。

使い方:
    python identity.py create   プロバイダーとテンプレートを作る
    python identity.py show     プロバイダー、テンプレート、証明ポリシーを表示する
    python identity.py delete --yes   テンプレート、プロバイダーの順に削除する

Terraform の AWS プロバイダーに、この 2 つのリソースがないため、boto3 で作る。
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 引数の解釈に使う。
import argparse
# 終了コードを返すために使う。
import sys
# 削除の完了を待つために使う。
import time

# boto3 が返すエラーの型。
from botocore.exceptions import ClientError

# ARN と信頼ドメインを組み立てる処理。
from agent_identity import naming
# セッション、設定、表示の共通の処理。
from common import aws_session, load_settings, say, show


def create(iam, settings) -> None:
    """プロバイダーを作り、その下に AgentCore Runtime 用のテンプレートを作る。"""
    provider_arn = naming.provider_arn(settings.account_id, settings.provider_name)

    # 1. プロバイダーを作る。エージェントの識別子の発行元になる。
    try:
        provider = iam.create_workload_identity_provider(
            ProviderName=settings.provider_name,
            Description="Hands-on 003: issuer of agent identities for AgentCore Runtime",
            # このアカウントの中だけで使うプロバイダーにする。
            ResourceScope="ACCOUNT",
            # 識別子を spiffe://<信頼ドメイン>/... の形式にする。
            Scheme="SPIFFE",
            # 信頼ドメイン。識別子の先頭の部分になる。
            WorkloadIdentityDomain=naming.trust_domain(settings.account_id),
        )
        show("プロバイダーを作成した", _without_metadata(provider))
    except ClientError as error:
        # 同じ名前のプロバイダーがある場合は、作り直さずに先へ進む。
        if error.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        say(f"プロバイダー {settings.provider_name} はすでにある。作成を省く。")

    # 2. テンプレートを作る。識別子の形式と、どのサービスが証明できるか（証明ポリシー）を決める。
    #    AWS が公開しているテンプレート定義を使うと、形式と証明ポリシーの両方が書き込まれる。
    try:
        template = iam.create_workload_identity_template(
            TemplateDefinition={
                # Runtime ごとに 1 つの ID を付ける定義。
                "TemplateDefinitionArn": naming.RUNTIME_DEFINITION_ARN,
                # 定義の中の変数に入れる値。
                "ReplacementValues": {
                    "Name": {"Values": [settings.template_name]},
                    "WorkloadIdentityProviderArn": {"Values": [provider_arn]},
                },
            }
        )
        show("テンプレートを作成した", _without_metadata(template))
    except ClientError as error:
        if error.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        say(f"テンプレート {settings.template_name} はすでにある。作成を省く。")


def describe(iam, settings) -> None:
    """プロバイダー、テンプレート、証明ポリシーの現在の内容を表示する。"""
    provider_arn = naming.provider_arn(settings.account_id, settings.provider_name)
    template_arn = naming.template_arn(settings.account_id, settings.template_name)
    # プロバイダー。信頼ドメインと、外部向けの署名の鍵の情報が返る。
    show("プロバイダー", _without_metadata(iam.get_workload_identity_provider(WorkloadIdentityProviderArn=provider_arn)))
    # テンプレート。識別子の形式（PathPattern）が返る。
    show("テンプレート", _without_metadata(iam.get_workload_identity_template(WorkloadIdentityTemplateArn=template_arn)))
    # 証明ポリシー。どのサービスが、このテンプレートで ID を要求できるかを決めている。
    policy = iam.get_workload_identity_template_attestation_policy(WorkloadIdentityTemplateArn=template_arn)
    show("証明ポリシー", policy["AttestationPolicy"])


def delete(iam, settings) -> None:
    """テンプレート、プロバイダーの順に削除する。テンプレートが残っていると、プロバイダーを削除できない。"""
    provider_arn = naming.provider_arn(settings.account_id, settings.provider_name)
    template_arn = naming.template_arn(settings.account_id, settings.template_name)

    # 1. テンプレートを削除する。このテンプレートを使う Runtime は、以後の呼び出しがすべて 403 になる。
    try:
        iam.delete_workload_identity_template(WorkloadIdentityTemplateArn=template_arn)
        say(f"テンプレートを削除した: {template_arn}")
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchEntity":
            raise
        say(f"テンプレートはない: {template_arn}")

    # 2. プロバイダーを削除する。削除は非同期で、タスクの ID が返る。
    try:
        task = iam.delete_workload_identity_provider(WorkloadIdentityProviderArn=provider_arn)
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchEntity":
            raise
        say(f"プロバイダーはない: {provider_arn}")
        return
    say(f"プロバイダーの削除を開始した: {provider_arn}")

    # 3. 削除の完了を待つ。タスクの ID が返らない場合は、一覧で確かめる。
    task_id = task.get("DeletionTaskId")
    for _ in range(30):
        if task_id:
            status = iam.get_workload_identity_provider_deletion_status(DeletionTaskId=task_id)["Status"]
            say(f"削除の状態: {status}")
            if status in ("SUCCEEDED", "FAILED"):
                break
        elif not _provider_exists(iam, provider_arn):
            break
        time.sleep(5)

    # 4. 一覧を取り直し、残っていないことを確かめる。
    say("プロバイダーは残っていない。" if not _provider_exists(iam, provider_arn) else "プロバイダーが残っている。状態を確かめること。")


def _provider_exists(iam, provider_arn: str) -> bool:
    """アカウント単位のプロバイダーの一覧に、指定した ARN があるかを返す。"""
    providers = iam.list_workload_identity_providers(ResourceScope="ACCOUNT").get("WorkloadIdentityProviders", [])
    return any(provider.get("Arn") == provider_arn for provider in providers)


def _without_metadata(response: dict) -> dict:
    """応答から、HTTP のヘッダーなどの付帯情報を除く。"""
    return {key: value for key, value in response.items() if key != "ResponseMetadata"}


def main() -> int:
    """引数を読み、create、show、delete のどれかを実行する。"""
    parser = argparse.ArgumentParser(description="ワークロード ID プロバイダーとテンプレートを、作成・表示・削除する。")
    parser.add_argument("command", choices=["create", "show", "delete"])
    parser.add_argument("--yes", action="store_true", help="delete のときに、削除を実行する")
    args = parser.parse_args()

    settings = load_settings()
    # IAM はグローバルなサービス。リージョンの指定は、エンドポイントの選択に使われる。
    iam = aws_session().client("iam")

    if args.command == "create":
        create(iam, settings)
    elif args.command == "show":
        describe(iam, settings)
    else:
        # 削除の対象を先に表示する。--yes がなければ、表示だけで終わる。
        say(f"削除の対象: テンプレート {settings.template_name}、プロバイダー {settings.provider_name}")
        if not args.yes:
            say("削除するには --yes を付けて実行する。")
            return 1
        delete(iam, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
