"""公開する文書に載せる前に、アカウント ID などをダミーの値に置き換える。AWS を呼ばない。"""

from __future__ import annotations

import re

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
