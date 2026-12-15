"""比較に使う課題と、ツール呼び出しの課題で使うローカルのツール。AWS を呼ばない。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

_CATALOG: dict[str, dict[str, int]] = {
    "apple": {"unit_price_jpy": 120, "stock": 10},
    "orange": {"unit_price_jpy": 80, "stock": 4},
}

_ITEM_SCHEMA = {
    "json": {
        "type": "object",
        "properties": {
            "item": {
                "type": "string",
                "description": "商品の英語名。apple または orange。",
            }
        },
        "required": ["item"],
    }
}

_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "toolSpec": {
            "name": "get_unit_price",
            "description": "商品の単価（日本円）を返す。",
            "inputSchema": _ITEM_SCHEMA,
        }
    },
    {
        "toolSpec": {
            "name": "get_stock",
            "description": "商品の在庫数を返す。",
            "inputSchema": _ITEM_SCHEMA,
        }
    },
)


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    prompt: str
    tools: tuple[dict[str, Any], ...] = ()
    # 最終の出力にすべて含まれていれば「期待する値を含む」と判定する文字列。
    # 空の場合は判定しない。
    expected_substrings: tuple[str, ...] = ()


TASKS: tuple[Task, ...] = (
    Task(
        id="qa",
        title="通常の質問",
        prompt=(
            "Amazon Bedrock のクロスリージョン推論で、地理的（Geo）なプロファイルと"
            "グローバルなプロファイルの違いを、データの所在の観点から日本語 300 字以内で説明してください。"
        ),
    ),
    Task(
        id="codegen",
        title="コード生成",
        prompt=(
            "Python で、閉区間のリスト list[tuple[int, int]] を受け取り、重なる区間と接する区間を"
            "まとめた結果を開始位置の昇順で返す関数 merge_intervals を書いてください。"
            "型ヒントを付け、空のリストと、順序が整っていない入力を扱ってください。"
            "pytest のテストを 3 件付けてください。説明は 3 行以内にしてください。"
        ),
    ),
    Task(
        id="tool",
        title="ツール呼び出し",
        prompt=(
            "りんご（apple）を 3 個、みかん（orange）を 5 個注文します。"
            "ツールで単価と在庫を調べ、合計金額（日本円）と、在庫が不足する商品を答えてください。"
            "金額は桁区切りなしの数字で書いてください。"
        ),
        tools=_TOOLS,
        # 120 * 3 + 80 * 5 = 760。みかんは在庫 4 に対して注文 5 のため不足する。
        expected_substrings=("760", "不足"),
    ),
)


def execute_tool(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """ツールを実行する。失敗は例外にせず、モデルに返す error の値にする。"""
    if name not in ("get_unit_price", "get_stock"):
        return {"error": f"unknown tool: {name}"}
    if not isinstance(arguments, Mapping):
        return {"error": "arguments must be an object"}
    item = arguments.get("item")
    if item is None:
        return {"error": "missing argument: item"}
    # モデルが作る引数は、スキーマと違う型（配列など）になることがある。
    if not isinstance(item, str):
        return {"error": "item must be a string"}
    if item not in _CATALOG:
        return {"error": f"unknown item: {item}"}
    if name == "get_unit_price":
        return {"item": item, "unit_price_jpy": _CATALOG[item]["unit_price_jpy"]}
    return {"item": item, "stock": _CATALOG[item]["stock"]}


def check_expectation(task: Task, output_text: str) -> bool | None:
    if not task.expected_substrings:
        return None
    return all(expected in output_text for expected in task.expected_substrings)


def select_tasks(task_ids: Iterable[str] | None) -> list[Task]:
    """ID で課題を選ぶ。順序は定義の順。"""
    if task_ids is None:
        return list(TASKS)
    wanted = set(task_ids)
    unknown = wanted - {t.id for t in TASKS}
    if unknown:
        raise ValueError(f"unknown task id: {', '.join(sorted(unknown))}")
    return [t for t in TASKS if t.id in wanted]
