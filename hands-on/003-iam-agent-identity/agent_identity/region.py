"""環境変数から、スクリプトが使うリージョンを決める。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 環境変数の入れ物の型（os.environ や辞書）に使う。
from collections.abc import Mapping

# リージョンを読む環境変数。先に書いたものを優先する。
# Terraform の AWS プロバイダーは AWS_REGION、AWS_DEFAULT_REGION の順に読む。
# infra/ のリソースと同じリージョンを使うため、同じ順にする。
REGION_VARIABLES = ("AWS_REGION", "AWS_DEFAULT_REGION")


def resolve_region(environ: Mapping[str, str]) -> str | None:
    """環境変数からリージョンを返す。どちらも設定されていなければ None を返す。

    boto3 は AWS_DEFAULT_REGION だけを読み、AWS_REGION を読まない。
    AWS_REGION だけを設定した場合に、設定ファイルのリージョンが使われないように、ここで値を決める。
    """
    for name in REGION_VARIABLES:
        # 空の文字列は、設定されていないものとして扱う。
        value = environ.get(name)
        if value:
            return value
    return None
