"""集計の結果を Markdown にする。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# モデルの出力に含まれるバッククォートの長さを数えるために使う。
import re
# 型の注釈に使う。
from typing import Mapping, Sequence

# 実行の記録と、集計した行の型を使う。
from .metrics import RunRecord, SummaryRow
# アカウント ID などをダミーの値に置き換える関数を使う。
from .redact import redact

# 値がない欄に書く記号。空欄と「0」を区別するために使う。
_DASH = "—"

# 表の見出し。_summary_cells が返す値と同じ順に並べる。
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
    # 値がない場合は記号を、ある場合は小数点以下 digits 桁の文字列を返す。
    return _DASH if value is None else f"{value:.{digits}f}"


def _summary_cells(row: SummaryRow) -> list[str]:
    # 「期待する値を含む回数」は「含んだ回数/確かめた回数」で書く。確かめていない場合は記号。
    expectation = (
        f"{row.expectation_met}/{row.expectation_checked}" if row.expectation_checked else _DASH
    )
    # 失敗は回数とエラーコードを書く。失敗がない場合は記号。
    failure = f"{row.failures} 回: {', '.join(row.error_codes)}" if row.failures else _DASH
    # _HEADERS と同じ順で、1 行分のセルを返す。
    return [
        # モデル ID はコードの書式にする。
        f"`{row.model_id}`",
        # 課題の ID。
        row.task_id,
        # 実行回数（失敗を含む）。
        str(row.runs),
        # 応答時間の中央値は小数点以下 2 桁。
        _number(row.median_elapsed_seconds, 2),
        # 入力トークン数の平均は整数に丸める。
        _number(row.mean_input_tokens, 0),
        # 出力トークン数の平均は整数に丸める。
        _number(row.mean_output_tokens, 0),
        # 費用は 1 回あたりが 1 セント未満になるため、小数点以下 6 桁で書く。
        _DASH if row.mean_cost_usd is None else f"{row.mean_cost_usd:.6f}",
        # Converse を呼んだ回数の最大値。
        str(row.max_turns),
        # 期待する値を含む回数。
        expectation,
        # 停止理由をカンマで並べる。成功が 0 回の場合は記号。
        ", ".join(row.stop_reasons) or _DASH,
        # 失敗の回数とエラーコード。
        failure,
    ]


def render_summary_table(rows: Sequence[SummaryRow]) -> str:
    # 1 行目は見出し、2 行目は列の寄せ方（数値の列は右寄せ）。
    lines = [
        "| " + " | ".join(_HEADERS) + " |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    # 3 行目以降に、集計した行を 1 行ずつ足す。
    lines += ["| " + " | ".join(_summary_cells(row)) + " |" for row in rows]
    # 行を改行でつなぎ、末尾にも改行を付ける。
    return "\n".join(lines) + "\n"


def _fence(text: str) -> str:
    """本文に含まれるバッククォートの連続より 1 つ長いフェンスを返す。"""
    # 本文の中で最も長いバッククォートの連続の長さを求める。ない場合は 0。
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    # モデルの出力が ``` を含んでいても、コードブロックが途中で閉じないようにする。
    return "`" * max(3, longest + 1)


def render_outputs(records: Sequence[RunRecord]) -> str:
    """実行ごとの出力を並べる。失敗した実行はエラーコードだけを書く。"""
    # モデルと課題の組ごとに、何回目の実行かを数える辞書。
    counts: dict[tuple[str, str], int] = {}
    # 実行ごとの節を入れるリスト。
    sections: list[str] = []
    # 記録を実行した順に 1 件ずつ書く。
    for record in records:
        # この記録が属する組。
        key = (record.model_id, record.task_id)
        # この組の実行回数を 1 増やす。
        counts[key] = counts.get(key, 0) + 1
        # 見出しに、モデル、課題、何回目かを書く。
        heading = f"### `{record.model_id}` / {record.task_id} / {counts[key]} 回目"
        if record.ok:
            # 成功した実行は、出力をコードブロックに入れる。
            fence = _fence(record.output_text)
            body = f"{fence}text\n{record.output_text}\n{fence}"
        else:
            # 失敗した実行は、エラーコードだけを書く。メッセージは ARN を含むことがあるため書かない。
            body = f"エラー: `{record.error_code}`"
        # 見出しと本文を 1 つの節にする。
        sections.append(f"{heading}\n\n{body}\n")
    # 節を空行で区切ってつなぐ。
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
    # 実行の条件（リージョン、実行回数など）を箇条書きにする。
    condition_lines = "".join(f"- {key}: {value}\n" for key, value in conditions.items())
    # 条件、集計の表、注記、出力の順に並べる。
    text = (
        "# 比較の結果\n\n"
        "## 実行の条件\n\n"
        f"{condition_lines}\n"
        "## 集計\n\n"
        f"{render_summary_table(rows)}\n"
        # 統計値の範囲を表の直後に書き、失敗した実行が数値に入っていないことを示す。
        "- 応答時間、トークン数、費用の見積もりは、成功した実行だけから求めている。"
        "実行回数は失敗を含む。\n"
        # 見積もりと請求額が別のものであることを書く。
        "- 費用の見積もりは、記録されたトークン数に `pricing.json` の料金を掛けた値で、請求額ではない。"
        "失敗した実行が消費したトークンを含まない。\n\n"
        "## 出力\n\n"
        f"{render_outputs(records)}"
    )
    # このファイルはリポジトリに入れるため、最後に全体を置き換えに通す。
    return redact(text)
