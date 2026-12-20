"""比較に使う課題と、ツール呼び出しの課題で使うローカルのツール。AWS を呼ばない。

ツールの定義の形の出典:
https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use-inference-call.html
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 値を書き換えないデータの入れ物を定義するために使う。
from dataclasses import dataclass
# 型の注釈に使う。
from typing import Any, Iterable, Mapping

# ツールが返す固定のデータ。外部のサービスを呼ばず、毎回同じ結果にするために、このファイルに置く。
_CATALOG: dict[str, dict[str, int]] = {
    # りんご: 単価 120 円、在庫 10 個。
    "apple": {"unit_price_jpy": 120, "stock": 10},
    # みかん: 単価 80 円、在庫 4 個。注文の 5 個に足りない値にしてある。
    "orange": {"unit_price_jpy": 80, "stock": 4},
}

# 2 つのツールで共通の、引数の定義（JSON Schema）。Converse では "json" のキーの下に書く。
_ITEM_SCHEMA = {
    "json": {
        # 引数の全体はオブジェクト。
        "type": "object",
        "properties": {
            # 引数は item の 1 つだけ。
            "item": {
                # 型は文字列。
                "type": "string",
                # モデルは、この説明を読んで値を決める。取り得る値を書いておく。
                "description": "商品の英語名。apple または orange。",
            }
        },
        # item は省略できない。
        "required": ["item"],
    }
}

# Converse の toolConfig.tools に渡す、ツールの定義。
_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "toolSpec": {
            # モデルが toolUse.name に書く名前。
            "name": "get_unit_price",
            # モデルは、この説明を読んで、どのツールを使うかを決める。
            "description": "商品の単価（日本円）を返す。",
            # 引数の定義。
            "inputSchema": _ITEM_SCHEMA,
        }
    },
    {
        "toolSpec": {
            # 在庫を返すツール。
            "name": "get_stock",
            "description": "商品の在庫数を返す。",
            "inputSchema": _ITEM_SCHEMA,
        }
    },
)


# frozen=True で、課題の内容を実行中に書き換えられないようにする。
@dataclass(frozen=True)
class Task:
    # 課題の ID。--tasks の引数と、結果の表に使う。
    id: str
    # 人が読むための名前。
    title: str
    # モデルに渡す文。
    prompt: str
    # この課題で使えるツールの定義。空の場合はツールを渡さない。
    tools: tuple[dict[str, Any], ...] = ()
    # 最終の出力にすべて含まれていれば「期待する値を含む」と判定する文字列。
    # 空の場合は判定しない。
    expected_substrings: tuple[str, ...] = ()


# 比較に使う 3 つの課題。Ergo の用途（質問への回答、コード生成、エージェント）に合わせた。
TASKS: tuple[Task, ...] = (
    # 課題 1: 知識を問う質問。応答時間と出力トークン数の基準になる。
    Task(
        id="qa",
        title="通常の質問",
        prompt=(
            "Amazon Bedrock のクロスリージョン推論で、地理的（Geo）なプロファイルと"
            "グローバルなプロファイルの違いを、データの所在の観点から日本語 300 字以内で説明してください。"
        ),
    ),
    # 課題 2: コード生成。Ergo はコーディング向けのモデルのため入れた。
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
    # 課題 3: ツール呼び出し。モデルがツールを呼び、結果を使って答えるまでの往復を見る。
    Task(
        id="tool",
        title="ツール呼び出し",
        prompt=(
            "りんご（apple）を 3 個、みかん（orange）を 5 個注文します。"
            "ツールで単価と在庫を調べ、合計金額（日本円）と、在庫が不足する商品を答えてください。"
            "金額は桁区切りなしの数字で書いてください。"
        ),
        # 単価と在庫の 2 つのツールを渡す。
        tools=_TOOLS,
        # 120 * 3 + 80 * 5 = 760。みかんは在庫 4 に対して注文 5 のため不足する。
        expected_substrings=("760", "不足"),
    ),
)


def execute_tool(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """ツールを実行する。失敗は例外にせず、モデルに返す error の値にする。"""
    # 定義していない名前のツールは実行しない。
    if name not in ("get_unit_price", "get_stock"):
        return {"error": f"unknown tool: {name}"}
    # 引数がオブジェクトでない場合（文字列や配列）は、.get を呼ぶ前に返す。
    if not isinstance(arguments, Mapping):
        return {"error": "arguments must be an object"}
    # 商品名を取り出す。
    item = arguments.get("item")
    # 商品名がない場合。
    if item is None:
        return {"error": "missing argument: item"}
    # モデルが作る引数は、スキーマと違う型（配列など）になることがある。
    if not isinstance(item, str):
        return {"error": "item must be a string"}
    # 一覧にない商品名の場合。
    if item not in _CATALOG:
        return {"error": f"unknown item: {item}"}
    # 単価のツールは、商品名と単価を返す。
    if name == "get_unit_price":
        return {"item": item, "unit_price_jpy": _CATALOG[item]["unit_price_jpy"]}
    # 残りは在庫のツール。商品名と在庫数を返す。
    return {"item": item, "stock": _CATALOG[item]["stock"]}


def check_expectation(task: Task, output_text: str) -> bool | None:
    # 確かめる文字列がない課題は、判定しない（None）。
    if not task.expected_substrings:
        return None
    # すべての文字列が出力に含まれていれば True。内容の正しさの全体を判定するものではない。
    return all(expected in output_text for expected in task.expected_substrings)


def select_tasks(task_ids: Iterable[str] | None) -> list[Task]:
    """ID で課題を選ぶ。順序は定義の順。"""
    # 指定がない場合は、すべての課題を使う。
    if task_ids is None:
        return list(TASKS)
    # 重複を除いて、指定された ID の集合にする。
    wanted = set(task_ids)
    # 定義にない ID を求める。
    unknown = wanted - {t.id for t in TASKS}
    # 定義にない ID がある場合は、AWS を呼ぶ前に例外にする。
    if unknown:
        raise ValueError(f"unknown task id: {', '.join(sorted(unknown))}")
    # 定義の順を保って、指定された課題だけを返す。
    return [t for t in TASKS if t.id in wanted]
