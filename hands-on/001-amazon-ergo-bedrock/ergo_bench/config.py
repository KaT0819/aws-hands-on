"""引数と環境変数から実行の設定を決める。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 値を書き換えないデータの入れ物を定義するために使う。
from dataclasses import dataclass
# 型の注釈に使う。
from typing import Mapping

# Amazon Ergo-1.0 はクロスリージョン推論だけに対応しており、基のモデル ID（amazon.ergo-1.0）は呼べない。
# 既定は、料金が低く、呼び出し元にできるリージョンが多いグローバルのプロファイルにしている。
# 米国の中だけで処理する必要がある場合は、us.amazon.ergo-1.0 を指定する。
# https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html
DEFAULT_ERGO_MODEL_ID = "global.amazon.ergo-1.0"

# Amazon Ergo-1.0 は出力の上限の一部を推論に使う。公式ドキュメントは 8,192 以上を指定するよう案内している。
# 比較を公平にするため、比較対象のモデルにも同じ値を使う。
# https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0-coding-tools.html
DEFAULT_MAX_TOKENS = 8192

# 既定は 1 回。回数を増やすと費用の上限も同じ割合で増えるため、増やす場合は引数で明示する。
DEFAULT_RUNS = 1


# frozen=True で、決めた設定を実行中に書き換えられないようにする。
@dataclass(frozen=True)
class Config:
    # 1 つ目が Ergo、2 つ目以降が比較対象。表もこの順に並ぶ。
    model_ids: tuple[str, ...]
    # 呼び出し元のリージョン。None の場合は、boto3 の既定の解決を使う。
    region: str | None
    # 認証に使うプロファイル名。None の場合は、boto3 の既定の解決を使う。
    profile: str | None
    # 課題ごと、モデルごとの実行回数。
    runs: int
    # 1 回の呼び出しの出力トークンの上限。
    max_tokens: int
    # 実行する課題の ID。None の場合は、すべての課題を実行する。
    task_ids: tuple[str, ...] | None


def _split(value: str | None) -> list[str]:
    """カンマ区切りの文字列を、空の要素を除いたリストにする。"""
    # None は空の文字列として扱い、前後の空白を除き、空の要素を捨てる。
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _positive(name: str, value: int | None, default: int) -> int:
    # 指定がない場合は、既定値を使う。
    if value is None:
        return default
    # 0 以下の値は、何も実行しない設定や、費用の上限の計算の誤りになるため、例外にする。
    if value <= 0:
        raise ValueError(f"{name} must be positive: {value}")
    # 検証を通った値を返す。
    return value


def resolve_config(
    *,
    env: Mapping[str, str],
    ergo_model_id: str | None,
    models: str | None,
    region: str | None,
    profile: str | None,
    runs: int | None,
    max_tokens: int | None,
    tasks: str | None,
) -> Config:
    """引数を優先し、なければ環境変数を使う。

    リージョンとプロファイルが両方とも指定されていない場合は None のままにし、
    boto3 の既定の解決（共有の設定ファイルなど）に任せる。
    アカウントに固有の値（プロファイル名など）を、既定値としてコードに書かない。

    os.environ を直接読まずに env を引数で受け取るのは、テストで環境変数を差し替えるため。
    """
    # Ergo のモデル ID は、引数、環境変数、既定値の順に決める。
    ergo = ergo_model_id or env.get("ERGO_MODEL_ID") or DEFAULT_ERGO_MODEL_ID
    # --models が指定された場合は、空の文字列でも環境変数より優先する（比較対象なしで実行できる）。
    compare = _split(models) if models is not None else _split(env.get("COMPARE_MODEL_IDS"))
    # --tasks の値を、課題の ID のリストにする。
    task_ids = _split(tasks)
    # 決めた値を 1 つの設定にまとめて返す。
    return Config(
        # dict.fromkeys は、順序を保ったまま重複を除く。同じモデルを 2 回呼んで費用が増えることを避ける。
        model_ids=tuple(dict.fromkeys([ergo, *compare])),
        # boto3 は AWS_REGION を読み取らないため、ここで読み、クライアントの生成のときに引数で渡す。
        # AWS CLI と同じく、AWS_REGION を AWS_DEFAULT_REGION より優先する。
        region=region or env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION"),
        # プロファイルは、引数、環境変数 AWS_PROFILE の順に決める。
        profile=profile or env.get("AWS_PROFILE"),
        # 実行回数。指定がなければ 1 回。
        runs=_positive("runs", runs, DEFAULT_RUNS),
        # 出力トークンの上限。指定がなければ 8,192。
        max_tokens=_positive("max_tokens", max_tokens, DEFAULT_MAX_TOKENS),
        # 課題の指定がない場合は None にし、すべての課題を実行する。
        task_ids=tuple(task_ids) if task_ids else None,
    )
