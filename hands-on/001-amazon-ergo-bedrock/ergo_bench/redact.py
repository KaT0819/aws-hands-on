"""公開する文書に載せる前に、アカウント ID などをダミーの値に置き換える。AWS を呼ばない。"""

from __future__ import annotations

import re
from typing import Any

DUMMY_ACCOUNT_ID = "123456789012"

_ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
_ACCESS_KEY_ID = re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def redact(text: str | None) -> str | None:
    """12 桁の数字、アクセスキー ID、メールアドレスをダミーの値に置き換える。

    12 桁の数字は、アカウント ID 以外の値であっても置き換える。
    """
    if text is None:
        return None
    text = _ACCOUNT_ID.sub(DUMMY_ACCOUNT_ID, text)
    text = _ACCESS_KEY_ID.sub(lambda m: m.group(1) + "X" * 16, text)
    return _EMAIL.sub("user@example.com", text)


def redact_value(value: Any) -> Any:
    """入れ子の dict と list をたどり、文字列だけを redact に通す。

    JSON にした文字列の全体を置き換えると、小数部が 12 桁の数値も書き換わるため、
    数値はそのまま残す。
    """
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    return value
