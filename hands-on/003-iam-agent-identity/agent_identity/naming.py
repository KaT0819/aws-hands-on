"""IAM のエージェント ID に関する ARN と識別子を組み立てる。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# Runtime の名前の検査に使う。
import re
# セッション ID に付ける乱数に使う。
import uuid

# AgentCore Runtime 用のテンプレート定義（AWS が公開している、識別子の形式と証明ポリシーの定義）。
# アカウント単位のプロバイダーで、Runtime ごとに 1 つの ID を付ける定義を使う。
RUNTIME_DEFINITION_ARN = (
    "arn:aws:iam::aws:workload-identity-template-definition/"
    "bedrock-agentcore.amazonaws.com/runtime/account-provider-default:1"
)

# Runtime の名前に使える文字。英字で始まり、英数字とアンダースコアで 48 文字まで。ハイフンは使えない。
_RUNTIME_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,47}$")


def trust_domain(account_id: str) -> str:
    """アカウント単位のプロバイダーに設定する信頼ドメイン（識別子の先頭の部分）を返す。"""
    # コンソールの自動作成と同じ形式（<アカウント ID>.aws.internal）にする。
    return f"{account_id}.aws.internal"


def provider_arn(account_id: str, provider_name: str) -> str:
    """ワークロード ID プロバイダーの ARN を返す。バケットポリシーの Issuer と比べる値になる。"""
    return f"arn:aws:iam::{account_id}:workload-identity-provider/{provider_name}"


def template_arn(account_id: str, template_name: str) -> str:
    """ワークロード ID テンプレートの ARN を返す。Runtime の作成時に渡す値になる。"""
    return f"arn:aws:iam::{account_id}:workload-identity-template/{template_name}"


def subject(account_id: str, region: str, runtime_name: str, runtime_id: str) -> str:
    """Runtime 1 つの識別子（SPIFFE ID）を返す。テンプレート定義の形式に合わせている。"""
    # 形式: spiffe://<信頼ドメイン>/<リージョン>/bedrock-agentcore/runtime/<名前>/<Runtime ID>
    return f"spiffe://{trust_domain(account_id)}/{region}/bedrock-agentcore/runtime/{runtime_name}/{runtime_id}"


def subject_pattern(account_id: str, region: str, runtime_name: str) -> str:
    """同じ名前の Runtime すべてに一致する、識別子のパターンを返す。"""
    # Runtime ID は「名前-乱数」のため、「名前-*」で、作り直した Runtime にも一致する。
    return subject(account_id, region, runtime_name, f"{runtime_name}-*")


def log_group_name(runtime_id: str) -> str:
    """Runtime が自動で作るロググループの名前を返す。片付けで削除する対象になる。"""
    return f"/aws/bedrock-agentcore/runtimes/{runtime_id}-DEFAULT"


def validate_runtime_name(name: str) -> str:
    """Runtime の名前が、サービスの受け付ける形式かを確かめる。"""
    # 形式に合わない名前は、API を呼ぶ前にエラーにする。
    if not _RUNTIME_NAME.match(name):
        raise ValueError(f"Runtime の名前に使えない文字、または長さです: {name!r}（英字で始まる英数字と _ の 48 文字まで）")
    return name


def new_session_id(runtime_name: str) -> str:
    """呼び出しに使うセッション ID を作る。33 文字以上が必要なため、名前に UUID を付ける。"""
    # 呼び出しごとに別のセッション（別の microVM）になるように、乱数を付ける。
    return f"{runtime_name}-{uuid.uuid4()}"
