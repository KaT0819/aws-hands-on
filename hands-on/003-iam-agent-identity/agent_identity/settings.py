"""Terraform の出力から、スクリプトの設定を作る。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# terraform output の結果は JSON で受け取る。
import json
# terraform コマンドを実行するために使う。
import subprocess
# 設定をまとめる入れ物に使う。
from dataclasses import dataclass
# infra/ の場所を表すために使う。
from pathlib import Path

# Runtime の名前の検査。
from .naming import validate_runtime_name

# スクリプトが必要とする出力の名前。
_REQUIRED = (
    "bucket_name",
    "object_key",
    "ecr_repository_url",
    "image_tag",
    "execution_role_arn",
    "provider_name",
    "template_name",
    "runtime_names",
    "restrict_to_agent_a",
)


@dataclass(frozen=True)
class Settings:
    """スクリプトが使う値。名前は infra/ の変数で決め、ここでは決めない。"""

    bucket_name: str
    object_key: str
    image_uri: str
    execution_role_arn: str
    provider_name: str
    template_name: str
    runtime_names: list[str]
    restricted: bool

    @property
    def account_id(self) -> str:
        """実行ロールの ARN（arn:aws:iam::<アカウント ID>:role/...）から、アカウント ID を取り出す。"""
        return self.execution_role_arn.split(":")[4]


def from_outputs(outputs: dict) -> Settings:
    """`terraform output -json` の辞書から設定を作る。足りない出力があればエラーにする。"""
    # 出力が空なら、まだ apply していない。
    if not outputs:
        raise ValueError("Terraform の出力がありません。先に infra/ で terraform apply を実行してください。")
    # 足りない出力を、名前を挙げて知らせる。
    missing = [name for name in _REQUIRED if name not in outputs]
    if missing:
        raise ValueError(f"Terraform の出力に次の値がありません: {', '.join(missing)}")
    # 各出力は {"value": ...} の形で入っている。
    values = {name: outputs[name]["value"] for name in _REQUIRED}
    return Settings(
        bucket_name=values["bucket_name"],
        object_key=values["object_key"],
        # Runtime に渡すイメージの URI は、リポジトリの URL にタグを付けたもの。
        image_uri=f"{values['ecr_repository_url']}:{values['image_tag']}",
        execution_role_arn=values["execution_role_arn"],
        provider_name=values["provider_name"],
        template_name=values["template_name"],
        # Runtime の名前は、API を呼ぶ前に形式を確かめる。
        runtime_names=[validate_runtime_name(name) for name in values["runtime_names"]],
        restricted=bool(values["restrict_to_agent_a"]),
    )


def load(infra_dir: Path) -> Settings:
    """infra_dir で `terraform output -json` を実行し、設定を作る。"""
    try:
        # 標準出力（JSON）と標準エラー（Terraform のエラー文）を、分けて取り込む。
        completed = subprocess.run(
            ["terraform", f"-chdir={infra_dir}", "output", "-json"],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as error:
        # 取り込んだ標準エラーは、何もしなければ表示されない。Terraform のエラー文を、そのまま呼び出し元に渡す。
        # terraform init の前に実行した場合などに、ここを通る。呼び出し元（common.load_settings）が表示して終了する。
        raise ValueError(f"terraform output が失敗しました（終了コード {error.returncode}）。\n{(error.stderr or '').strip()}") from error
    return from_outputs(json.loads(completed.stdout))
