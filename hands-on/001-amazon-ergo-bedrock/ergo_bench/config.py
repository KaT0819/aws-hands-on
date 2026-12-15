"""引数と環境変数から実行の設定を決める。AWS を呼ばない。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

DEFAULT_ERGO_MODEL_ID = "global.amazon.ergo-1.0"
# Amazon Ergo-1.0 は出力の上限の一部を推論に使う。公式ドキュメントは 8,192 以上を指定するよう案内している。
DEFAULT_MAX_TOKENS = 8192
DEFAULT_RUNS = 1


@dataclass(frozen=True)
class Config:
    model_ids: tuple[str, ...]
    region: str | None
    profile: str | None
    runs: int
    max_tokens: int
    task_ids: tuple[str, ...] | None


def _split(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _positive(name: str, value: int | None, default: int) -> int:
    if value is None:
        return default
    if value <= 0:
        raise ValueError(f"{name} must be positive: {value}")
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
    """
    ergo = ergo_model_id or env.get("ERGO_MODEL_ID") or DEFAULT_ERGO_MODEL_ID
    compare = _split(models) if models is not None else _split(env.get("COMPARE_MODEL_IDS"))
    task_ids = _split(tasks)
    return Config(
        model_ids=tuple(dict.fromkeys([ergo, *compare])),
        region=region or env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION"),
        profile=profile or env.get("AWS_PROFILE"),
        runs=_positive("runs", runs, DEFAULT_RUNS),
        max_tokens=_positive("max_tokens", max_tokens, DEFAULT_MAX_TOKENS),
        task_ids=tuple(task_ids) if task_ids else None,
    )
