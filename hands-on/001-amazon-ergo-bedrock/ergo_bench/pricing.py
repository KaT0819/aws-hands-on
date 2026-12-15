"""トークン数から費用を見積もる。AWS を呼ばない。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping

_PER_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    """100 万トークンあたりの料金（USD）。キャッシュの料金は公開されていないモデルでは None。"""

    input_per_mtok: Decimal
    output_per_mtok: Decimal
    cache_read_per_mtok: Decimal | None = None
    cache_write_per_mtok: Decimal | None = None


@dataclass(frozen=True)
class Usage:
    """Converse API の usage に対応するトークン数。"""

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if value < 0:
                raise ValueError(f"{name} must not be negative: {value}")

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )


def estimate_cost(usage: Usage, price: Price | None) -> Decimal | None:
    """費用の見積もり（USD）を返す。

    料金が分からない場合は None を返す。キャッシュのトークンが記録されているのに
    キャッシュの料金が分からない場合も、過少な値を返さないために None を返す。
    """
    if price is None:
        return None
    parts = [
        (usage.input_tokens, price.input_per_mtok),
        (usage.output_tokens, price.output_per_mtok),
        (usage.cache_read_tokens, price.cache_read_per_mtok),
        (usage.cache_write_tokens, price.cache_write_per_mtok),
    ]
    total = Decimal(0)
    for tokens, rate in parts:
        if tokens == 0:
            continue
        if rate is None:
            return None
        total += Decimal(tokens) * rate / _PER_MILLION
    return total


def _rate(model_id: str, entry: Mapping[str, Any], key: str, *, required: bool) -> Decimal | None:
    raw = entry.get(key)
    if raw is None:
        if required:
            raise ValueError(f"{model_id}: '{key}' is required")
        return None
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f"{model_id}: '{key}' is not a number: {raw!r}") from exc
    # NaN と無限大は Decimal への変換に成功するため、大小の比較の前に除く。
    if not value.is_finite():
        raise ValueError(f"{model_id}: '{key}' must be a finite number: {raw!r}")
    if value < 0:
        raise ValueError(f"{model_id}: '{key}' must not be negative: {raw!r}")
    return value


def parse_price_table(data: Mapping[str, Any]) -> dict[str, Price]:
    """pricing.json の内容を、モデル ID から Price への対応に変える。"""
    table: dict[str, Price] = {}
    for model_id, entry in data.get("models", {}).items():
        table[model_id] = Price(
            input_per_mtok=_rate(model_id, entry, "input", required=True),
            output_per_mtok=_rate(model_id, entry, "output", required=True),
            cache_read_per_mtok=_rate(model_id, entry, "cache_read", required=False),
            cache_write_per_mtok=_rate(model_id, entry, "cache_write", required=False),
        )
    return table


def load_price_table(path: Path) -> dict[str, Price]:
    return parse_price_table(json.loads(Path(path).read_text(encoding="utf-8")))


def output_cost_upper_bound(
    model_ids: Iterable[str],
    *,
    calls_per_run: int,
    runs: int,
    max_tokens: int,
    prices: Mapping[str, Price],
) -> Decimal | None:
    """すべての呼び出しが出力トークンの上限に達した場合の、出力の費用（USD）を返す。

    入力トークンの費用を含まない。料金が分からないモデルがある場合は None を返す。
    """
    total = Decimal(0)
    for model_id in model_ids:
        price = prices.get(model_id)
        if price is None:
            return None
        total += price.output_per_mtok * max_tokens * calls_per_run * runs / _PER_MILLION
    return total
