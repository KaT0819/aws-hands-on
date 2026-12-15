"""Converse API の応答から値を取り出し、実行の記録を集計する。AWS を呼ばない。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from statistics import mean, median
from typing import Any, Mapping, Sequence

from .pricing import Price, Usage, estimate_cost


@dataclass(frozen=True)
class RunRecord:
    """1 つのモデルに 1 つの課題を 1 回解かせた結果。"""

    model_id: str
    task_id: str
    ok: bool
    elapsed_seconds: float
    usage: Usage
    turns: int
    stop_reason: str | None
    output_text: str
    error_code: str | None = None
    expectation_met: bool | None = None
    # AWS のエラーメッセージは ARN（アカウント ID）を含むことがある。
    # 公開する表には使わず、公開しない生データにだけ書き出す。
    error_message: str | None = None


@dataclass(frozen=True)
class SummaryRow:
    """モデルと課題の組ごとの集計。統計値は成功した実行だけから求める。"""

    model_id: str
    task_id: str
    runs: int
    failures: int
    median_elapsed_seconds: float | None
    mean_input_tokens: float | None
    mean_output_tokens: float | None
    mean_cost_usd: Decimal | None
    max_turns: int
    expectation_met: int
    expectation_checked: int
    stop_reasons: tuple[str, ...]
    error_codes: tuple[str, ...]


def _content_blocks(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return list(response.get("output", {}).get("message", {}).get("content", []))


def usage_from_response(response: Mapping[str, Any]) -> Usage:
    usage = response.get("usage", {})
    return Usage(
        input_tokens=usage.get("inputTokens", 0),
        output_tokens=usage.get("outputTokens", 0),
        cache_read_tokens=usage.get("cacheReadInputTokens", 0),
        cache_write_tokens=usage.get("cacheWriteInputTokens", 0),
    )


def text_from_response(response: Mapping[str, Any]) -> str:
    """text のブロックだけをつなげる。推論（reasoningContent）のブロックは含めない。"""
    return "".join(block["text"] for block in _content_blocks(response) if "text" in block)


def tool_uses_from_response(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [block["toolUse"] for block in _content_blocks(response) if "toolUse" in block]


def _distinct(values: Sequence[str | None]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v for v in values if v))


def _mean_cost(records: Sequence[RunRecord], price: Price | None) -> Decimal | None:
    costs = [estimate_cost(r.usage, price) for r in records]
    if not costs or any(c is None for c in costs):
        return None
    return sum(costs, Decimal(0)) / len(costs)


def summarize(records: Sequence[RunRecord], prices: Mapping[str, Price]) -> list[SummaryRow]:
    """記録をモデルと課題の組ごとにまとめる。順序は最初に現れた順。"""
    groups: dict[tuple[str, str], list[RunRecord]] = {}
    for record in records:
        groups.setdefault((record.model_id, record.task_id), []).append(record)

    rows: list[SummaryRow] = []
    for (model_id, task_id), group in groups.items():
        succeeded = [r for r in group if r.ok]
        checked = [r for r in group if r.expectation_met is not None]
        rows.append(
            SummaryRow(
                model_id=model_id,
                task_id=task_id,
                runs=len(group),
                failures=len(group) - len(succeeded),
                median_elapsed_seconds=(
                    median(r.elapsed_seconds for r in succeeded) if succeeded else None
                ),
                mean_input_tokens=(
                    mean(r.usage.input_tokens for r in succeeded) if succeeded else None
                ),
                mean_output_tokens=(
                    mean(r.usage.output_tokens for r in succeeded) if succeeded else None
                ),
                mean_cost_usd=_mean_cost(succeeded, prices.get(model_id)),
                max_turns=max(r.turns for r in group),
                expectation_met=sum(1 for r in checked if r.expectation_met),
                expectation_checked=len(checked),
                stop_reasons=_distinct([r.stop_reason for r in succeeded]),
                error_codes=_distinct([r.error_code for r in group if not r.ok]),
            )
        )
    return rows
