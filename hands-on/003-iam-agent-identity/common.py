"""identity.py、runtimes.py、invoke.py、cloudtrail.py が共通で使う処理。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 結果を JSON で表示するために使う。
import json
# 環境変数を読むために使う。
import os
# エラーの表示と終了に使う。
import sys
# このファイルの場所から infra/ を求めるために使う。
from pathlib import Path
# 型の注釈に使う。
from typing import Any

# AWS SDK。
import boto3

# 環境変数からリージョンを決める処理。
from agent_identity.region import resolve_region
# 表示の前に、アカウント ID などをダミーの値に置き換える処理。
from agent_identity.redact import redact, redact_value
# Terraform の出力から設定を作る処理。
from agent_identity.settings import Settings, load

# Terraform のコードの場所（このファイルと同じディレクトリの infra/）。
INFRA_DIR = Path(__file__).resolve().parent / "infra"


def aws_session() -> boto3.Session:
    """環境変数 AWS_PROFILE と AWS_REGION から、boto3 のセッションを作る。"""
    # AWS_REGION、AWS_DEFAULT_REGION の順に読む（Terraform の AWS プロバイダーと同じ順）。
    region = resolve_region(os.environ)
    # リージョンが決まっていないと、どこにリソースを作るかが環境の設定しだいになるため、止める。
    if region is None:
        sys.exit("環境変数 AWS_REGION を設定してください（例: export AWS_REGION=us-west-2）。")
    # boto3 は AWS_REGION を読まないため、決めた値を明示して渡す。
    # 渡さないと、プロファイルの設定ファイルのリージョン（なければ未設定）が使われる。
    # プロファイルは、boto3 が AWS_PROFILE から読む。
    return boto3.Session(region_name=region)


def load_settings() -> Settings:
    """infra/ の Terraform の出力から、名前や ARN を読む。"""
    try:
        return load(INFRA_DIR)
    except ValueError as error:
        # apply の前に実行した場合や、terraform output が失敗した場合は、理由（Terraform のエラー文を含む）を表示して止める。
        sys.exit(str(error))


def say(text: str) -> None:
    """1 行を表示する。アカウント ID などは、ダミーの値に置き換える。"""
    print(redact(text), flush=True)


def show(title: str, value: Any) -> None:
    """題と、JSON にした値を表示する。日時などの JSON にできない値は、文字列にする。"""
    print(f"--- {title}", flush=True)
    print(json.dumps(redact_value(json.loads(json.dumps(value, default=str))), ensure_ascii=False, indent=2), flush=True)
