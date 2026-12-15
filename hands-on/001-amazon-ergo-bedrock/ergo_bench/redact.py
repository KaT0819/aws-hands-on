"""公開する文書に載せる前に、アカウント ID などをダミーの値に置き換える。AWS を呼ばない。"""

# 型の注釈を文字列として扱う。
from __future__ import annotations

# 置き換える対象を正規表現で探す。
import re
# 型の注釈に使う。
from typing import Any

# AWS のドキュメントが例として使うアカウント ID。実在のアカウントを指さない値にする。
DUMMY_ACCOUNT_ID = "123456789012"

# 前後が数字でない、ちょうど 12 桁の数字。13 桁以上の数字の一部には一致させない。
_ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
# アクセスキー ID。AKIA（長期）または ASIA（一時）で始まる 20 文字。
_ACCESS_KEY_ID = re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b")
# メールアドレス。@ の後ろにドットを 1 つ以上含むものに限る。
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def redact(text: str | None) -> str | None:
    """12 桁の数字、アクセスキー ID、メールアドレスをダミーの値に置き換える。

    12 桁の数字は、アカウント ID 以外の値であっても置き換える。
    """
    # エラーメッセージがない記録（None）は、そのまま返す。
    if text is None:
        return None
    # 12 桁の数字をダミーのアカウント ID にする。ARN の中の値もここで置き換わる。
    text = _ACCOUNT_ID.sub(DUMMY_ACCOUNT_ID, text)
    # アクセスキー ID は、先頭の 4 文字を残して残りを X にする。種類が分かるようにするため。
    text = _ACCESS_KEY_ID.sub(lambda m: m.group(1) + "X" * 16, text)
    # メールアドレスを、例示用のドメインのアドレスにする。
    return _EMAIL.sub("user@example.com", text)


def redact_value(value: Any) -> Any:
    """入れ子の dict と list をたどり、文字列だけを redact に通す。

    JSON にした文字列の全体を置き換えると、小数部が 12 桁の数値も書き換わるため、
    数値はそのまま残す。
    """
    # 文字列は置き換えに通す。
    if isinstance(value, str):
        return redact(value)
    # dict は、値を 1 つずつ同じ関数に通す。キーは固定の名前のため、そのまま残す。
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    # list と tuple は、要素を 1 つずつ同じ関数に通す。JSON に書くため list で返す。
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    # 数値、真偽値、None は、そのまま返す。
    return value
