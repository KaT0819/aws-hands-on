"""トークン数から費用を見積もる。AWS を呼ばない。

料金の出典: https://aws.amazon.com/bedrock/pricing/
料金の値そのものは pricing.json に置き、このファイルは計算だけを受け持つ。
"""

# 型の注釈を文字列として扱い、クラスの定義の中で自分の型名（Usage）を書けるようにする。
from __future__ import annotations

# pricing.json を読むために使う。
import json
# 値を書き換えないデータの入れ物を、短い記述で定義するために使う。
from dataclasses import dataclass
# 料金は float ではなく Decimal で計算する。float は 0.1 のような値を正確に表せないため。
from decimal import Decimal, InvalidOperation
# ファイルのパスを OS の違いに左右されない形で扱う。
from pathlib import Path
# 型の注釈に使う。
from typing import Any, Iterable, Mapping

# 料金表は「100 万トークンあたりの USD」で書かれているため、割る数を定数にする。
_PER_MILLION = Decimal(1_000_000)


# frozen=True で、作ったあとに値を書き換えられないようにする。
@dataclass(frozen=True)
class Price:
    """100 万トークンあたりの料金（USD）。キャッシュの料金は公開されていないモデルでは None。"""

    # 入力トークンの料金。
    input_per_mtok: Decimal
    # 出力トークンの料金。推論のトークンも出力として課金される。
    output_per_mtok: Decimal
    # キャッシュから読んだ入力トークンの料金。料金表にないモデルは None。
    cache_read_per_mtok: Decimal | None = None
    # キャッシュに書き込んだ入力トークンの料金。料金表にないモデルは None。
    cache_write_per_mtok: Decimal | None = None


@dataclass(frozen=True)
class Usage:
    """Converse API の usage に対応するトークン数。"""

    # 応答の usage.inputTokens に対応する。
    input_tokens: int
    # 応答の usage.outputTokens に対応する。
    output_tokens: int
    # 応答の usage.cacheReadInputTokens に対応する。キャッシュを使わない場合は 0。
    cache_read_tokens: int = 0
    # 応答の usage.cacheWriteInputTokens に対応する。キャッシュを使わない場合は 0。
    cache_write_tokens: int = 0

    def __post_init__(self) -> None:
        # dataclass が値を入れた直後に呼ばれる。4 つの値を順に調べる。
        for name, value in vars(self).items():
            # 負のトークン数は、費用を実際より小さく見せるため、例外にする。
            if value < 0:
                raise ValueError(f"{name} must not be negative: {value}")

    def __add__(self, other: Usage) -> Usage:
        # ツールを使う課題は Converse を複数回呼ぶため、回ごとのトークン数を足せるようにする。
        return Usage(
            # 入力トークンの合計。
            self.input_tokens + other.input_tokens,
            # 出力トークンの合計。
            self.output_tokens + other.output_tokens,
            # キャッシュから読んだトークンの合計。
            self.cache_read_tokens + other.cache_read_tokens,
            # キャッシュに書き込んだトークンの合計。
            self.cache_write_tokens + other.cache_write_tokens,
        )


def estimate_cost(usage: Usage, price: Price | None) -> Decimal | None:
    """費用の見積もり（USD）を返す。

    料金が分からない場合は None を返す。キャッシュのトークンが記録されているのに
    キャッシュの料金が分からない場合も、過少な値を返さないために None を返す。
    """
    # 料金表にないモデルは計算できないため、0 ではなく None を返す。
    if price is None:
        return None
    # トークン数と、その種類の料金を組にして並べる。
    parts = [
        # 入力トークン。
        (usage.input_tokens, price.input_per_mtok),
        # 出力トークン。
        (usage.output_tokens, price.output_per_mtok),
        # キャッシュから読んだトークン。
        (usage.cache_read_tokens, price.cache_read_per_mtok),
        # キャッシュに書き込んだトークン。
        (usage.cache_write_tokens, price.cache_write_per_mtok),
    ]
    # 合計は Decimal の 0 から始める。
    total = Decimal(0)
    # 種類ごとに費用を計算して足す。
    for tokens, rate in parts:
        # トークンが 0 の種類は、料金が分からなくても結果に影響しないため、とばす。
        if tokens == 0:
            continue
        # トークンがあるのに料金が分からない場合は、合計を出さない。
        if rate is None:
            return None
        # トークン数 × 100 万トークンあたりの料金 ÷ 100 万。
        total += Decimal(tokens) * rate / _PER_MILLION
    # すべての種類を足した値を返す。
    return total


def _rate(model_id: str, entry: Mapping[str, Any], key: str, *, required: bool) -> Decimal | None:
    # pricing.json の 1 つのモデルの項目から、key の値を取り出す。
    raw = entry.get(key)
    # 値が書かれていない場合。
    if raw is None:
        # 入力と出力の料金は必須のため、ない場合は例外にする。
        if required:
            raise ValueError(f"{model_id}: '{key}' is required")
        # キャッシュの料金は任意のため、None を返す。
        return None
    try:
        # 文字列を経由して Decimal に変える。float を直接渡すと 2 進数の誤差が入るため。
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        # 数として読めない値は、どのモデルのどの項目かが分かる例外にする。
        raise ValueError(f"{model_id}: '{key}' is not a number: {raw!r}") from exc
    # NaN と無限大は Decimal への変換に成功するため、大小の比較の前に除く。
    if not value.is_finite():
        raise ValueError(f"{model_id}: '{key}' must be a finite number: {raw!r}")
    # 負の料金は、費用の上限の計算を実際より小さくするため、例外にする。
    if value < 0:
        raise ValueError(f"{model_id}: '{key}' must not be negative: {raw!r}")
    # 検証を通った値を返す。
    return value


def parse_price_table(data: Mapping[str, Any]) -> dict[str, Price]:
    """pricing.json の内容を、モデル ID から Price への対応に変える。"""
    # 結果を入れる辞書。キーはモデル ID（推論プロファイルの ID を含む）。
    table: dict[str, Price] = {}
    # "models" の下の項目を 1 つずつ読む。"models" がない場合は空として扱う。
    for model_id, entry in data.get("models", {}).items():
        # 1 つのモデルの料金を検証しながら Price に変える。
        table[model_id] = Price(
            # 入力の料金は必須。
            input_per_mtok=_rate(model_id, entry, "input", required=True),
            # 出力の料金は必須。
            output_per_mtok=_rate(model_id, entry, "output", required=True),
            # キャッシュの読み出しの料金は任意。
            cache_read_per_mtok=_rate(model_id, entry, "cache_read", required=False),
            # キャッシュの書き込みの料金は任意。
            cache_write_per_mtok=_rate(model_id, entry, "cache_write", required=False),
        )
    # モデル ID から Price を引ける辞書を返す。
    return table


def load_price_table(path: Path) -> dict[str, Price]:
    # ファイルを UTF-8 で読み、JSON として解釈してから、料金表に変える。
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
    # 合計は Decimal の 0 から始める。
    total = Decimal(0)
    # 呼ぶ予定のモデルを 1 つずつ足す。
    for model_id in model_ids:
        # このモデルの料金を引く。
        price = prices.get(model_id)
        # 料金が分からないモデルが 1 つでもあれば、上限を計算できないため None を返す。
        if price is None:
            return None
        # 出力の料金 × maxTokens × 1 回の実行での呼び出し回数 × 実行回数 ÷ 100 万。
        total += price.output_per_mtok * max_tokens * calls_per_run * runs / _PER_MILLION
    # 全モデルの合計を返す。呼び出す側は、この値を --max-cost-usd と比べる。
    return total
