"""外部の API へ送る文に、送ってはいけない文字列がないかを検査する。"""

import re

from agent_test import questions, redact

# 電話番号の区切りに使われる文字。
DASH = "[-ー－‐]"
# 種類と、その形。1 つでも当てはまれば送らない。
# 日本語の文字は単語の一部として扱われるため、前後の区切りに \b を使わず、英数字でないことを確かめる。
PATTERNS = {
    "12 桁の数字": redact.ACCOUNT_ID,
    "ARN": re.compile(r"(?<![0-9A-Za-z])arn:aws"),
    "メールアドレス": re.compile(r"[\w.+-]+[@＠][\w-]+(?:\.[\w-]+)+"),
    # 区切りでつながる数字の全体を 1 つの番号として読む。日付（最後が 2 桁）は当てはまらない。
    "電話番号": re.compile(rf"\+?(?<!\d)\d+(?:{DASH}\d+)+{DASH}\d{{3,}}(?:{DASH}\d+)*|(?<!\d)0\d{{9,10}}(?!\d)"),
    "AWS のアクセスキー": re.compile(r"(?<![0-9A-Za-z])(?:AKIA|ASIA)[A-Z0-9]{16}(?![0-9A-Za-z])"),
    "Google の API キー": re.compile(r"(?<![0-9A-Za-z])AIza[0-9A-Za-z_-]{35}"),
    "秘密鍵": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "URL": re.compile(r"https?://"),
}
# 保存した会話にある、例示用の連絡先。例示用だと確認した値だけを、完全に一致する場合に限って通す。
REVIEWED = {
    "電話番号": {"03-1234-5678", "090-1234-5678"},
    "メールアドレス": {"t.yamada@insurance.example.co.jp"},
}


class PrivateDataFound(RuntimeError):
    """送ってはいけない文字列が見つかった。"""


def find(text, known=()):
    """見つかった種類の一覧を返す。known は、文に入っていてはいけない値（プロジェクト ID など）。"""
    # 見つかった値をすべて調べる。確認済みの値と 1 文字でも違うものがあれば止める。
    kinds = [kind for kind, pattern in PATTERNS.items()
             if any(m.group() not in REVIEWED.get(kind, ()) for m in pattern.finditer(text))]
    return kinds + ["環境変数の値"] * any(value and value in text for value in known)


def check(items, known=()):
    """返事をすべて調べ、見つかったら場所と種類だけを知らせて止める。値は出さない。"""
    found = [f"{i['run']} {i['conversation']}:{i['turn']} {'、'.join(kinds)}" for i in items
             if (kinds := find(questions.build_state(i["customer"], i["reply"]), known))]
    if found:
        raise PrivateDataFound("送信できない文字列があります:\n" + "\n".join(found))


def mask(text, known=()):
    """エラーの文を画面に出す前に、送ってはいけない文字列を伏せる。"""
    for value in filter(None, known):
        text = text.replace(value, "***")
    for pattern in PATTERNS.values():
        text = pattern.sub("***", text)
    return text
