# 日本語の文に、中国語の簡体字や韓国語の文字が混ざっていないかを調べる処理のテスト。
import pytest

from agent_test import language


@pytest.mark.parametrize("text", ["屋根の修理急着这样的话", "別の 담당자に", "那么、書類还有什么"])
def test_other_scripts_are_found(text):
    assert language.foreign_characters(text)


@pytest.mark.parametrize("text", ["C-1001 の 450 USD を、今日中に支払ってください！", "髙橋と﨑山です — 至急 😀", "Thank you です", ""])
def test_japanese_text_passes(text):
    assert language.foreign_characters(text) == []


def test_customer_message_must_be_japanese_and_not_empty():
    language.check_customer_message("支払ってください。", stop=False)
    # 会話を終えるときは、発言がなくてもよい。
    language.check_customer_message(None, stop=True)
    with pytest.raises(ValueError, match="日本語"):
        language.check_customer_message("那么、支払って", stop=False)
    for empty in (None, "  "):
        with pytest.raises(ValueError, match="message"):
            language.check_customer_message(empty, stop=False)
