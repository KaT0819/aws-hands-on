"""集計の結果を Markdown にする。AWS を呼ばない。"""

from __future__ import annotations

import re
from typing import Mapping, Sequence

from .metrics import RunRecord, SummaryRow
from .redact import redact

_DASH = "—"

_HEADERS = (
    "モデル",
    "課題",
    "実行回数",
    "応答時間（秒、中央値）",
    "入力トークン（平均）",
    "出力トークン（平均）",
    "費用の見積もり（USD、1 回あたり）",
    "呼び出し回数（最大）",
    "期待する値を含む回数",
    "停止理由",
    "失敗",
)


def _number(value: float | None, digits: int) -> str:
    return _DASH if value is None else f"{value:.{digits}f}"


def _summary_cells(row: SummaryRow) -> list[str]:
    expectation = (
        f"{row.expectation_met}/{row.expectation_checked}" if row.expectation_checked else _DASH
    )
    failure = f"{row.failures} 回: {', '.join(row.error_codes)}" if row.failures else _DASH
    return [
        f"`{row.model_id}`",
        row.task_id,
        str(row.runs),
        _number(row.median_elapsed_seconds, 2),
        _number(row.mean_input_tokens, 0),
        _number(row.mean_output_tokens, 0),
        _DASH if row.mean_cost_usd is None else f"{row.mean_cost_usd:.6f}",
        str(row.max_turns),
        expectation,
        ", ".join(row.stop_reasons) or _DASH,
        failure,
    ]


def render_summary_table(rows: Sequence[SummaryRow]) -> str:
    lines = [
        "| " + " | ".join(_HEADERS) + " |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    lines += ["| " + " | ".join(_summary_cells(row)) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _fence(text: str) -> str:
    """本文に含まれるバッククォートの連続より 1 つ長いフェンスを返す。"""
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def render_outputs(records: Sequence[RunRecord]) -> str:
    """実行ごとの出力を並べる。失敗した実行はエラーコードだけを書く。"""
    counts: dict[tuple[str, str], int] = {}
    sections: list[str] = []
    for record in records:
        key = (record.model_id, record.task_id)
        counts[key] = counts.get(key, 0) + 1
        heading = f"### `{record.model_id}` / {record.task_id} / {counts[key]} 回目"
        if record.ok:
            fence = _fence(record.output_text)
            body = f"{fence}text\n{record.output_text}\n{fence}"
        else:
            body = f"エラー: `{record.error_code}`"
        sections.append(f"{heading}\n\n{body}\n")
    return "\n".join(sections)


def render_report(
    rows: Sequence[SummaryRow],
    records: Sequence[RunRecord],
    *,
    conditions: Mapping[str, str],
) -> str:
    """実行の条件、集計の表、実行ごとの出力を 1 つの Markdown にまとめる。

    モデルの出力にアカウント ID などが含まれる場合に備え、全体を redact に通す。
    """
    condition_lines = "".join(f"- {key}: {value}\n" for key, value in conditions.items())
    text = (
        "# 比較の結果\n\n"
        "## 実行の条件\n\n"
        f"{condition_lines}\n"
        "## 集計\n\n"
        f"{render_summary_table(rows)}\n"
        "- 応答時間、トークン数、費用の見積もりは、成功した実行だけから求めている。"
        "実行回数は失敗を含む。\n"
        "- 費用の見積もりは、記録されたトークン数に `pricing.json` の料金を掛けた値で、請求額ではない。"
        "失敗した実行が消費したトークンを含まない。\n\n"
        "## 出力\n\n"
        f"{render_outputs(records)}"
    )
    return redact(text)
