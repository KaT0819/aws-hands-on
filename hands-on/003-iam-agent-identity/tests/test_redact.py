"""出力に含まれる値をダミーに置き換える処理のテスト。"""

from agent_identity.redact import redact, redact_value


def test_account_id_in_arn_is_replaced():
    assert redact("arn:aws:iam::999988887777:role/x") == "arn:aws:iam::123456789012:role/x"


def test_account_id_in_spiffe_id_is_replaced():
    assert redact("spiffe://999988887777.aws.internal/us-west-2") == "spiffe://123456789012.aws.internal/us-west-2"


def test_longer_digit_runs_are_kept():
    assert redact("1234567890123") == "1234567890123"


def test_access_key_id_keeps_only_prefix():
    assert redact("ASIAABCDEFGHIJKLMNOP") == "ASIAXXXXXXXXXXXXXXXX"


def test_email_is_replaced():
    assert redact("a.b@example.co.jp") == "user@example.com"


def test_none_is_returned_as_is():
    assert redact(None) is None


def test_nested_values_are_replaced_and_numbers_kept():
    value = {"arn": "arn:aws:s3:::b-999988887777", "n": 999988887777, "list": ["999988887777", 1.5, None]}
    assert redact_value(value) == {"arn": "arn:aws:s3:::b-123456789012", "n": 999988887777, "list": ["123456789012", 1.5, None]}
