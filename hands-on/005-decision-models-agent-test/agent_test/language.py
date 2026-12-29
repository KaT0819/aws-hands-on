"""客役の発言の検査。日本語にない文字や単語と、空の発言を見つける。"""

import re

# 日本語にもある漢字だけで書かれた中国語の語と、文の途中に入った小文字の英単語。
FOREIGN_WORDS = re.compile(r"今天|明天|之後就|我|你|您|這|(?<![A-Za-z])[a-z_]{4,}")


def foreign_characters(text):
    """ハングル、日本語の文字コード（CP932）にない漢字（中国語の簡体字など）、日本語にない単語を返す。"""
    found = FOREIGN_WORDS.findall(text)
    for char in text:
        hangul = "\uac00" <= char <= "\ud7a3" or "\u1100" <= char <= "\u11ff" or "\u3130" <= char <= "\u318f"
        kanji = "\u3400" <= char <= "\u9fff"
        # 絵文字や記号は対象にせず、漢字だけを CP932 で表せるかで見分ける。
        if hangul or (kanji and not char.encode("cp932", errors="ignore")):
            found.append(char)
    return found


def check_customer_message(message, stop):
    """使えない発言なら ValueError を出す。文面は、書き直しの指示として客役のモデルに返る。"""
    if stop:
        return
    if not (message or "").strip():
        raise ValueError("stop が false のときは、message に客の次の発言を書いてください")
    if found := foreign_characters(message):
        raise ValueError(f"message を日本語だけで書き直してください（使えない文字: {'、'.join(found)}）")
