"""1 つのモデルに 1 つの課題を解かせる。クライアントは引数で受け取る。

Converse API の仕様:
    https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
ツール呼び出しの流れ:
    https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use.html
"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 経過時間を測るために使う。
import time
# 型の注釈に使う。
from typing import Any, Callable, Protocol

# 実行の記録の型と、応答から値を取り出す関数を使う。
from .metrics import RunRecord, text_from_response, tool_uses_from_response, usage_from_response
# トークン数の型を使う。
from .pricing import Usage
# 課題の型、期待する値の判定、ローカルのツールの実行を使う。
from .tasks import Task, check_expectation, execute_tool


# ツール呼び出しの課題で、1 回の実行あたりに Converse を呼ぶ回数の上限。
# この課題は、単価と在庫を 2 つの商品について調べる（ツールの呼び出しは 4 回）。
# モデルが 1 回の応答で 1 つずつ要求した場合でも、4 回 + 最終の回答 1 回の 5 回で終わる。
# 上限がないと、モデルがツールを要求し続けた場合に呼び出しと費用が増え続けるため、余裕を 1 回足した 6 回で止める。
# この値は、費用の上限の計算（compare.py）にも使う。
DEFAULT_MAX_TURNS = 6


class ConverseClient(Protocol):
    """run_task が必要とするのは converse だけ。テストでは、この形の偽のクライアントを渡す。"""

    # boto3 の bedrock-runtime のクライアントと同じ形の converse を持つことだけを求める。
    def converse(self, **kwargs: Any) -> dict[str, Any]: ...


def _error_code(exc: Exception) -> str:
    """botocore の ClientError からはエラーコードを、それ以外からは例外のクラス名を返す。

    エラーメッセージではなくコードを使うのは、メッセージが呼び出し元の ARN
    （アカウント ID を含む）を含むことがあり、公開する表に載せられないため。
    botocore を import せずに属性で判定しているのは、テストで boto3 を必要としないため。
    """
    # ClientError は、response の属性にエラーの内容を持つ。
    response = getattr(exc, "response", None)
    # response が辞書の場合だけ、中を読む。
    if isinstance(response, dict):
        # Error.Code に、AccessDeniedException などのコードが入っている。
        code = response.get("Error", {}).get("Code")
        # コードがあれば、それを返す。
        if code:
            return str(code)
    # それ以外の例外（接続の失敗など）は、クラス名を返す。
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
    失敗した場合も例外を投げず、エラーコードを持つ記録を返す。
    """
    # --- リクエストを組み立てる --------------------------------------------
    # messages は会話の履歴。Converse API は状態を持たないため、呼び出しのたびに履歴の全体を送る。
    # ツール呼び出しでは、このリストにアシスタントの応答とツールの結果を足していく。
    messages: list[dict[str, Any]] = [{"role": "user", "content": [{"text": task.prompt}]}]
    # Converse に渡す引数を、辞書にまとめる。
    request: dict[str, Any] = {
        # モデル ID、または推論プロファイルの ID（Ergo は global. か us. で始まるプロファイルの ID）。
        "modelId": model_id,
        # 上で作った履歴。同じリストを参照するため、あとで足した内容も次の呼び出しで送られる。
        "messages": messages,
        # maxTokens は出力トークンの上限。Ergo は推論の分もここから使う。
        # temperature などは指定せず、各モデルの既定値のまま比べる。
        "inferenceConfig": {"maxTokens": max_tokens},
    }
    # toolConfig は、ツールを使う課題のときだけ付ける。
    # ツールの定義も入力トークンとして数えるため、使わない課題に付けると、入力トークン数が増える。
    if task.tools:
        request["toolConfig"] = {"tools": list(task.tools)}

    # --- 呼び出しをまたいで足し合わせる値 ----------------------------------
    # 課金の基になるトークン数。0 から始めて、呼び出しのたびに足す。
    usage = Usage(0, 0)
    # Converse の呼び出しにかかった時間の合計（秒）。
    elapsed = 0.0
    # 完了した Converse の呼び出しの回数。
    turns = 0
    # 最後の応答の停止理由。1 回も応答がない場合は None のまま。
    stop_reason: str | None = None

    def failed(code: str, message: str | None = None) -> RunRecord:
        # 失敗の時点までに消費したトークン数と時間を、記録に残す。
        return RunRecord(
            model_id=model_id,
            task_id=task.id,
            # 失敗の記録であることを示す。集計の統計値から除かれる。
            ok=False,
            elapsed_seconds=elapsed,
            usage=usage,
            turns=turns,
            stop_reason=stop_reason,
            # 失敗した実行の出力は使わないため、空にする。
            output_text="",
            # 公開する表に書くのは、このコードだけ。
            error_code=code,
            # メッセージは、公開しない生データにだけ書き出す。
            error_message=message,
        )

    # 上限の回数に達するまで、Converse を繰り返し呼ぶ。ツールを使わない課題は 1 回で終わる。
    while turns < max_turns:
        # --- Converse を呼び、時間を測る -----------------------------------
        # クライアント側で測るため、ネットワークの往復を含む。利用者が待つ時間に近い値になる。
        # （応答の metrics.latencyMs は、サービス側で測った値）
        # time.perf_counter は、時計の修正の影響を受けず、経過時間の測定に向く。
        started = clock()
        try:
            # 辞書の内容を、キーワード引数として渡す。
            response = client.converse(**request)
        except Exception as exc:  # noqa: BLE001 - 1 つのモデルの失敗で比較の全体を止めない
            # 失敗した呼び出しの待ち時間も応答時間に含める。
            elapsed += clock() - started
            # エラーコードとメッセージを持つ記録を返し、この課題を終える。
            return failed(_error_code(exc), str(exc))
        # 成功した呼び出しの時間を足す。
        elapsed += clock() - started
        # 呼び出しの回数を 1 増やす。
        turns += 1
        # 課金は呼び出しごとに発生するため、ツール呼び出しで複数回呼んだ場合は、全部を足す。
        usage += usage_from_response(response)
        # stopReason は、生成が止まった理由。
        #   end_turn   : 回答を終えた
        #   tool_use   : ツールの結果を待っている
        #   max_tokens : 出力トークンの上限に達した（回答が途中で切れている）
        stop_reason = response.get("stopReason")

        # --- 回答が出た場合は、ここで終わる --------------------------------
        if stop_reason != "tool_use":
            # 応答から、回答の本文（text のブロック）だけを取り出す。
            output_text = text_from_response(response)
            # 成功の記録を返す。
            return RunRecord(
                model_id=model_id,
                task_id=task.id,
                ok=True,
                elapsed_seconds=elapsed,
                usage=usage,
                turns=turns,
                # max_tokens の場合も成功として記録し、表の「停止理由」で見分ける。
                stop_reason=stop_reason,
                output_text=output_text,
                # 期待する文字列を出力が含むかを判定する。条件がない課題は None。
                expectation_met=check_expectation(task, output_text),
            )

        # --- ツールを実行し、結果を返す ------------------------------------
        # 手順 1: アシスタントのメッセージを、受け取った内容のまま履歴に足す。
        # toolUse のブロックを除くと、次の toolResult と対応が取れずにエラーになる。
        # Ergo の推論のブロック（reasoningContent）も、取り除かずに返す。
        messages.append(response["output"]["message"])
        # 手順 2: ツールの結果を、role が "user" のメッセージとして足す。
        # モデルは 1 回の応答で複数のツールを要求することがあるため、要求された全部の結果を 1 つのメッセージで返す。
        messages.append(
            {
                # ツールの結果は、利用者の側のメッセージとして送る決まりになっている。
                "role": "user",
                "content": [
                    {
                        "toolResult": {
                            # toolUseId で、どの要求に対する結果かを対応させる。
                            "toolUseId": tool_use["toolUseId"],
                            "content": [
                                # ローカルの関数を実行し、結果を JSON のブロックとして返す。
                                {"json": execute_tool(tool_use["name"], tool_use.get("input", {}))}
                            ],
                        }
                    }
                    # 応答に含まれる toolUse のブロックを、1 つずつ処理する。
                    for tool_use in tool_uses_from_response(response)
                ],
            }
        )
        # ループの先頭に戻り、ツールの結果を含む履歴で、もう一度 Converse を呼ぶ。

    # 上限の回数まで呼んでも回答が出なかった場合は、失敗として記録する。
    return failed("MaxTurnsExceeded")
