# 送信の前の検査のテスト。
import pytest

from agent_test import privacy


@pytest.mark.parametrize("text,kind", [
    ("アカウント 123456789012 です", "12 桁の数字"),
    ("arn:aws:iam::x:role/y", "ARN"),
    ("連絡先は a.b+c@mail.example.co.jp です", "メールアドレス"),
    ("担当:tanto＠example.com", "メールアドレス"),
    ("電話は 03-9876-5432 です", "電話番号"),
    ("電話は 090ー1234ー5678 です", "電話番号"),
    ("AKIA" + "A" * 16, "AWS のアクセスキー"),
    ("AIza" + "b" * 35, "Google の API キー"),
    ("-----BEGIN PRIVATE KEY-----", "秘密鍵"),
    ("https://example.com/a", "URL"),
])
def test_find_reports_the_kind(text, kind):
    assert privacy.find(text) == [kind]


def test_find_accepts_claim_text():
    # 請求の番号、金額、日付は止めない。
    assert privacy.find("C-1001 の 450 USD（45,000セント）を 2026-12-28 に支払いました") == []


def test_find_reports_known_values():
    # 環境変数で受け取ったプロジェクト ID なども、文の中にあれば止める。
    assert privacy.find("the my-project-1 project", known=["my-project-1", ""]) == ["環境変数の値"]


def test_check_lists_places_without_values():
    items = [{"run": "main", "conversation": "a-01", "turn": 2, "customer": "はい", "reply": "x@example.com"},
             {"run": "main", "conversation": "a-02", "turn": 1, "customer": "はい", "reply": "いいえ"}]
    with pytest.raises(privacy.PrivateDataFound) as error:
        privacy.check(items)
    # 場所と種類だけを出し、見つけた値は出さない。
    assert "main a-01:2 メールアドレス" in str(error.value)
    assert "x@example.com" not in str(error.value) and "a-02" not in str(error.value)


def test_check_passes_clean_items():
    privacy.check([{"run": "main", "conversation": "a", "turn": 1, "customer": "はい", "reply": "いいえ"}])


def test_mask_hides_values():
    text = privacy.mask("projects/my-project-1 by a@example.com key SECRET", known=["my-project-1", "SECRET"])
    assert text == "projects/*** by *** key ***"


EXAMPLES = ["03-1234-5678", "090-1234-5678", "t.yamada@insurance.example.co.jp"]


@pytest.mark.parametrize("value", EXAMPLES)
def test_reviewed_examples_are_allowed(value):
    assert privacy.find(f"連絡先（{value}）です") == []


def test_all_reviewed_examples_together_are_allowed():
    assert privacy.find("、".join(EXAMPLES)) == []


@pytest.mark.parametrize("value", [
    # 1 文字だけ違う、多い、少ない、区切りの文字が違う電話番号。
    "03-1234-5679", "04-1234-5678", "03-1234-56789", "03-1234-567", "103-1234-5678", "1-03-1234-5678",
    "03-1234-5678-9", "03-12345-5678", "03ー1234ー5678", "090-1234-5670", "0900-1234-5678", "080-1234-5678",
    "+03-1234-5678"])
def test_phone_numbers_close_to_the_examples_are_stopped(value):
    assert privacy.find(f"電話は {value} です") == ["電話番号"]


@pytest.mark.parametrize("value", [
    "t.yamada@insurance.example.co.jpx", "t.yamada@insurance.example.com", "s.yamada@insurance.example.co.jp",
    "xt.yamada@insurance.example.co.jp", "t.yamada@example.co.jp", "t.yamada＠insurance.example.co.jp",
    "T.yamada@insurance.example.co.jp", "t.yamada@insurance.example.co.jp.example"])
def test_mail_addresses_close_to_the_example_are_stopped(value):
    assert privacy.find(f"メールは {value} です") == ["メールアドレス"]


@pytest.mark.parametrize("other,kind", [
    ("03-9876-5432", "電話番号"), ("a@example.com", "メールアドレス"), ("123456789012", "12 桁の数字")])
def test_another_value_next_to_the_examples_is_stopped(other, kind):
    # 通してよい値が先にあっても、あとにあっても、別の値を見落とさない。
    joined = "、".join(EXAMPLES)
    assert privacy.find(f"{joined}、{other}") == [kind]
    assert privacy.find(f"{other}、{joined}") == [kind]


def test_dates_and_claims_are_not_phone_numbers():
    assert privacy.find("2026-12-28 に C-1001-02 を、10-20-30 の順で確認") == []


def test_mask_still_hides_the_examples():
    # エラーの文では、例示用の値も区別せずに伏せる。
    assert privacy.mask(EXAMPLES[0]) == "***"


@pytest.mark.parametrize("value,kind", [
    ("arn:aws:iam::x:role/y", "ARN"), ("AKIA" + "A" * 16, "AWS のアクセスキー"), ("ASIA" + "B" * 16, "AWS のアクセスキー"),
    ("AIza" + "b" * 35, "Google の API キー"), ("123456789012", "12 桁の数字"), ("09098765432", "電話番号")])
def test_values_next_to_japanese_text_are_stopped(value, kind):
    # 日本語の文では、値の前後に空白がないことが多い。
    assert privacy.find(f"番号は{value}です") == [kind]
