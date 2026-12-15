from ergo_bench.redact import DUMMY_ACCOUNT_ID, redact

# 検査用の値は、文字列の連結で組み立てる（リポジトリの検査で実在の値と区別できるようにする）。
ACCOUNT = "9" * 12
ACCESS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
SESSION_KEY = "ASIA" + "ABCDEFGHIJKLMNOP"


def test_dummy_account_id_is_the_documentation_value():
    assert DUMMY_ACCOUNT_ID == "123456789012"


def test_account_id_in_arn_is_replaced():
    text = f"arn:aws:bedrock:us-west-2:{ACCOUNT}:inference-profile/global.amazon.ergo-1.0"
    assert redact(text) == (
        "arn:aws:bedrock:us-west-2:123456789012:inference-profile/global.amazon.ergo-1.0"
    )


def test_standalone_twelve_digit_number_is_replaced():
    assert redact(f'"Account": "{ACCOUNT}"') == '"Account": "123456789012"'


def test_longer_and_shorter_digit_runs_are_kept():
    text = "1234567890123 と 12345678901 と 2026-12-16"
    assert redact(text) == text


def test_access_key_ids_are_replaced():
    assert redact(f"{ACCESS_KEY} / {SESSION_KEY}") == "AKIAXXXXXXXXXXXXXXXX / ASIAXXXXXXXXXXXXXXXX"


def test_email_address_is_replaced():
    assert redact("連絡先 someone@example.co.jp まで") == "連絡先 user@example.com まで"


def test_text_without_sensitive_values_is_unchanged():
    text = "合計は 760 円です。global.amazon.ergo-1.0"
    assert redact(text) == text


def test_redact_none_returns_none():
    assert redact(None) is None


def test_redact_value_replaces_strings_inside_nested_structures_only():
    from ergo_bench.redact import redact_value

    value = {
        "elapsed_seconds": 0.000244140625,
        "tokens": 123456789012,
        "error_message": f"arn:aws:iam::{ACCOUNT}:user/x",
        "items": [f"id {ACCOUNT}", 1.5, None, True],
    }
    assert redact_value(value) == {
        "elapsed_seconds": 0.000244140625,
        "tokens": 123456789012,
        "error_message": "arn:aws:iam::123456789012:user/x",
        "items": ["id 123456789012", 1.5, None, True],
    }
