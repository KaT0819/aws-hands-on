"""設定の反映を待つあいだの 403 を、時間を置いて再試行する。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 待ち時間に使う。
import time
# 結果と試行の回数をまとめる入れ物に使う。
from dataclasses import dataclass
# 型の注釈に使う。
from typing import Any, Callable

# boto3 が返すエラーの型。
from botocore.exceptions import ClientError


@dataclass(frozen=True)
class Outcome:
    """再試行の結果。value は関数の戻り値、attempts は成功までに呼んだ回数。"""

    value: Any
    attempts: int


def is_access_denied(error: Exception) -> bool:
    """エラーが AccessDeniedException（HTTP 403）かどうかを返す。

    テンプレートの作成や証明ポリシーの変更のあと、数分のあいだ呼び出しが 403 になることがある。
    設定の誤りでも同じエラーになるため、決めた回数だけ再試行し、それでも続く場合は誤りとして扱う。
    """
    # boto3 のエラー以外は、再試行しない。
    if not isinstance(error, ClientError):
        return False
    # エラーコードと HTTP の状態の両方を確かめる。
    code = error.response.get("Error", {}).get("Code")
    status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code == "AccessDeniedException" and status == 403


def call_with_retry(
    func: Callable[[], Any],
    is_retryable: Callable[[Exception], bool],
    *,
    attempts: int,
    wait_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> Outcome:
    """func を呼び、再試行できるエラーなら wait_seconds 待ってから呼び直す。

    attempts 回呼んでも成功しない場合と、再試行できないエラーの場合は、そのエラーを送出する。
    """
    # 1 回目から attempts 回目まで順に試す。
    for attempt in range(1, attempts + 1):
        try:
            # 成功したら、戻り値と回数を返す。
            return Outcome(value=func(), attempts=attempt)
        except Exception as error:
            # 再試行できないエラーと、最後の試行のエラーは、そのまま呼び出し元に伝える。
            if not is_retryable(error) or attempt == attempts:
                raise
            # 何回目で、どのエラーだったかを呼び出し元に知らせる（端末への表示に使う）。
            if on_retry is not None:
                on_retry(attempt, error)
            # 設定の反映を待つ。
            sleep(wait_seconds)
    # attempts が 0 以下のときだけ、ここに来る。
    raise ValueError("attempts は 1 以上にしてください。")
