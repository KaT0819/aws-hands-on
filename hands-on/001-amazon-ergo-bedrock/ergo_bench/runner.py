"""1 つのモデルに 1 つの課題を解かせる。クライアントは引数で受け取る。"""

from __future__ import annotations

import time
from typing import Any, Callable, Protocol

from .metrics import RunRecord, text_from_response, tool_uses_from_response, usage_from_response
from .pricing import Usage
from .tasks import Task, check_expectation, execute_tool


# ツール呼び出しの課題で、1 回の実行あたりに Converse を呼ぶ回数の上限。
DEFAULT_MAX_TURNS = 6


class ConverseClient(Protocol):
    def converse(self, **kwargs: Any) -> dict[str, Any]: ...


def _error_code(exc: Exception) -> str:
    """botocore の ClientError からはエラーコードを、それ以外からは例外のクラス名を返す。"""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code")
        if code:
            return str(code)
    return type(exc).__name__


def run_task(
    client: ConverseClient,
    model_id: str,
    task: Task,
    *,
    max_tokens: int,
    max_turns: int = DEFAULT_MAX_TURNS,
    clock: Callable[[], float] = time.perf_counter,
) -> RunRecord:
    """課題を解かせ、結果を返す。

    応答時間は Converse の呼び出しにかかった時間の合計で、ローカルのツールの実行時間を含まない。
    モデルがツールを要求した場合は、ツールの結果を返して呼び出しを続ける。
    """
    messages: list[dict[str, Any]] = [{"role": "user", "content": [{"text": task.prompt}]}]
    request: dict[str, Any] = {
        "modelId": model_id,
        "messages": messages,
        "inferenceConfig": {"maxTokens": max_tokens},
    }
    if task.tools:
        request["toolConfig"] = {"tools": list(task.tools)}

    usage = Usage(0, 0)
    elapsed = 0.0
    turns = 0
    stop_reason: str | None = None

    def failed(code: str, message: str | None = None) -> RunRecord:
        return RunRecord(
            model_id=model_id,
            task_id=task.id,
            ok=False,
            elapsed_seconds=elapsed,
            usage=usage,
            turns=turns,
            stop_reason=stop_reason,
            output_text="",
            error_code=code,
            error_message=message,
        )

    while turns < max_turns:
        started = clock()
        try:
            response = client.converse(**request)
        except Exception as exc:  # noqa: BLE001 - 1 つのモデルの失敗で比較の全体を止めない
            # 失敗した呼び出しの待ち時間も応答時間に含める。
            elapsed += clock() - started
            return failed(_error_code(exc), str(exc))
        elapsed += clock() - started
        turns += 1
        usage += usage_from_response(response)
        stop_reason = response.get("stopReason")

        if stop_reason != "tool_use":
            output_text = text_from_response(response)
            return RunRecord(
                model_id=model_id,
                task_id=task.id,
                ok=True,
                elapsed_seconds=elapsed,
                usage=usage,
                turns=turns,
                stop_reason=stop_reason,
                output_text=output_text,
                expectation_met=check_expectation(task, output_text),
            )

        # 推論のブロックを含め、アシスタントのメッセージは受け取った内容のまま返す。
        messages.append(response["output"]["message"])
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "toolResult": {
                            "toolUseId": tool_use["toolUseId"],
                            "content": [
                                {"json": execute_tool(tool_use["name"], tool_use.get("input", {}))}
                            ],
                        }
                    }
                    for tool_use in tool_uses_from_response(response)
                ],
            }
        )

    return failed("MaxTurnsExceeded")
