"""Converse API の応答から値を取り出し、実行の記録を集計する。AWS を呼ばない。

応答の形の出典:
https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 値を書き換えないデータの入れ物を定義するために使う。
from dataclasses import dataclass
# 費用は Decimal で扱う。
from decimal import Decimal
# 平均と中央値の計算に使う。
from statistics import mean, median
# 型の注釈に使う。
from typing import Any, Mapping, Sequence

# 料金とトークン数の型、費用の計算を使う。
from .pricing import Price, Usage, estimate_cost


# frozen=True で、記録を作ったあとに書き換えられないようにする。
@dataclass(frozen=True)
class RunRecord:
    """1 つのモデルに 1 つの課題を 1 回解かせた結果。"""

    # 呼んだモデル（または推論プロファイル）の ID。
    model_id: str
    # 課題の ID（qa、codegen、tool）。
    task_id: str
    # Converse の呼び出しがエラーにならずに終わったか。
    ok: bool
    # 呼び出し元で測った所要時間（秒）。ネットワークの往復を含む。
    elapsed_seconds: float
    # この実行で使ったトークン数の合計。
    usage: Usage
    # Converse を呼んだ回数。ツールを使う課題では 2 以上になる。
    turns: int
    # 最後の応答の stopReason（end_turn、max_tokens、tool_use など）。
    stop_reason: str | None
    # 最後の応答の本文。
    output_text: str
    # 失敗した場合のエラーコード（AccessDeniedException など）。
    error_code: str | None = None
    # 期待する文字列を出力が含むか。確かめる条件がない課題と失敗した実行は None。
    expectation_met: bool | None = None
    # AWS のエラーメッセージは ARN（アカウント ID）を含むことがある。
    # 公開する表には使わず、公開しない生データにだけ書き出す。
    error_message: str | None = None


@dataclass(frozen=True)
class SummaryRow:
    """モデルと課題の組ごとの集計。統計値は成功した実行だけから求める。"""

    # 集計の対象のモデル ID。
    model_id: str
    # 集計の対象の課題 ID。
    task_id: str
    # 実行した回数（失敗を含む）。
    runs: int
    # 失敗した回数。
    failures: int
    # 成功した実行の所要時間の中央値。成功が 0 回の場合は None。
    median_elapsed_seconds: float | None
    # 成功した実行の入力トークン数の平均。
    mean_input_tokens: float | None
    # 成功した実行の出力トークン数の平均。
    mean_output_tokens: float | None
    # 成功した実行の費用の平均（USD）。料金が分からない場合は None。
    mean_cost_usd: Decimal | None
    # Converse を呼んだ回数の最大値。
    max_turns: int
    # 期待する文字列を含んでいた回数。
    expectation_met: int
    # 期待する文字列を確かめた回数。
    expectation_checked: int
    # 成功した実行に現れた stopReason の一覧。
    stop_reasons: tuple[str, ...]
    # 失敗した実行に現れたエラーコードの一覧。
    error_codes: tuple[str, ...]


def _content_blocks(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    # 応答の output.message.content を取り出す。途中のキーがない場合は空のリストにする。
    return list(response.get("output", {}).get("message", {}).get("content", []))


def usage_from_response(response: Mapping[str, Any]) -> Usage:
    # 応答の usage を取り出す。ない場合は空の辞書として扱う。
    usage = response.get("usage", {})
    # Converse API の名前（camelCase）を、このコードの名前に対応させる。
    return Usage(
        # 入力トークン数。
        input_tokens=usage.get("inputTokens", 0),
        # 出力トークン数。
        output_tokens=usage.get("outputTokens", 0),
        # キャッシュから読んだ入力トークン数。キャッシュを使わない応答にはないため、既定は 0。
        cache_read_tokens=usage.get("cacheReadInputTokens", 0),
        # キャッシュに書き込んだ入力トークン数。
        cache_write_tokens=usage.get("cacheWriteInputTokens", 0),
    )


def text_from_response(response: Mapping[str, Any]) -> str:
    """text のブロックだけをつなげる。推論（reasoningContent）のブロックは含めない。"""
    # Ergo の応答は reasoningContent のブロックが text の前に入るため、キーの有無で選ぶ。
    return "".join(block["text"] for block in _content_blocks(response) if "text" in block)


def tool_uses_from_response(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    # モデルがツールの実行を求めたブロック（toolUse）だけを取り出す。
    return [block["toolUse"] for block in _content_blocks(response) if "toolUse" in block]


def _distinct(values: Sequence[str | None]) -> tuple[str, ...]:
    # 空の値を除き、最初に現れた順を保ったまま重複を除く。dict はキーの挿入順を保つ。
    return tuple(dict.fromkeys(v for v in values if v))


def _mean_cost(records: Sequence[RunRecord], price: Price | None) -> Decimal | None:
    # 記録ごとに費用を見積もる。料金が分からない場合は None が入る。
    costs = [estimate_cost(r.usage, price) for r in records]
    # 記録がない場合と、見積もれない記録がある場合は、平均を出さない。
    if not costs or any(c is None for c in costs):
        return None
    # 合計を件数で割る。Decimal(0) を初期値にして、結果を Decimal に保つ。
    return sum(costs, Decimal(0)) / len(costs)


def summarize(records: Sequence[RunRecord], prices: Mapping[str, Price]) -> list[SummaryRow]:
    """記録をモデルと課題の組ごとにまとめる。順序は最初に現れた順。"""
    # (モデル ID, 課題 ID) をキーにして、記録をまとめる辞書。
    groups: dict[tuple[str, str], list[RunRecord]] = {}
    # 記録を 1 件ずつ、対応する組に入れる。
    for record in records:
        # キーがまだない場合は空のリストを作ってから追加する。
        groups.setdefault((record.model_id, record.task_id), []).append(record)

    # 集計した行を入れるリスト。
    rows: list[SummaryRow] = []
    # 組ごとに 1 行を作る。
    for (model_id, task_id), group in groups.items():
        # 成功した実行だけを取り出す。失敗した実行の時間とトークン数は統計に入れない。
        succeeded = [r for r in group if r.ok]
        # 期待する文字列を確かめた実行だけを取り出す。
        checked = [r for r in group if r.expectation_met is not None]
        rows.append(
            SummaryRow(
                model_id=model_id,
                task_id=task_id,
                # 実行した回数（失敗を含む）。
                runs=len(group),
                # 失敗した回数 = 全体 − 成功。
                failures=len(group) - len(succeeded),
                # 所要時間は、外れ値の影響を受けにくい中央値を使う。
                median_elapsed_seconds=(
                    median(r.elapsed_seconds for r in succeeded) if succeeded else None
                ),
                # 入力トークン数の平均。
                mean_input_tokens=(
                    mean(r.usage.input_tokens for r in succeeded) if succeeded else None
                ),
                # 出力トークン数の平均。
                mean_output_tokens=(
                    mean(r.usage.output_tokens for r in succeeded) if succeeded else None
                ),
                # 費用の平均。料金表にないモデルは None になる。
                mean_cost_usd=_mean_cost(succeeded, prices.get(model_id)),
                # Converse を呼んだ回数の最大値。失敗した実行も含める。
                max_turns=max(r.turns for r in group),
                # 期待する文字列を含んでいた回数。
                expectation_met=sum(1 for r in checked if r.expectation_met),
                # 期待する文字列を確かめた回数。
                expectation_checked=len(checked),
                # 成功した実行の stopReason。max_tokens があれば出力が途中で切れている。
                stop_reasons=_distinct([r.stop_reason for r in succeeded]),
                # 失敗した実行のエラーコード。
                error_codes=_distinct([r.error_code for r in group if not r.ok]),
            )
        )
    # モデルと課題の組ごとの行を返す。
    return rows
